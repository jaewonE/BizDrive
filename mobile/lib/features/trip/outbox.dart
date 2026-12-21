import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:path_provider/path_provider.dart';
import 'package:uuid/uuid.dart';

import '../../core/api.dart';
import '../../core/format.dart';
import '../../core/models.dart';
import '../../core/session.dart';

const maxPhotoBytes = 15728640;

class PhotoRejected implements Exception {
  const PhotoRejected(this.message);
  final String message;
  @override
  String toString() => message;
}

/// 시험에서 임시 폴더로 바꿔 넣는다.
final outboxDirectoryProvider = Provider<Future<Directory> Function()>(
  (_) => () async => Directory('${(await getApplicationDocumentsDirectory()).path}/outbox'));

/// 보내지 못한 항목을 다시 시도하는 간격. null이면 다시 시도하지 않는다.
final outboxRetryProvider = Provider<Duration?>((_) => const Duration(seconds: 15));

enum OutboxKind { start, update, finish, replace, expense, refuel }

/// queued: 보낼 차례 · conflict: 다른 사람이 먼저 고쳐 비교가 필요함 · rejected: 서버가 거절함(이유를 보여 준다)
enum OutboxStatus { queued, conflict, rejected }

class OutboxPhoto {
  const OutboxPhoto({required this.id, required this.contentType, required this.size, required this.sha256, required this.path});
  factory OutboxPhoto.fromJson(Json j) => OutboxPhoto(
    id: j['id'] as String, contentType: j['content_type'] as String, size: j['size'] as int, sha256: j['sha256'] as String, path: j['path'] as String);
  final String id, contentType, sha256, path;
  final int size;
  Json toJson() => {'id': id, 'content_type': contentType, 'size': size, 'sha256': sha256, 'path': path};
  Json toRequest() => {'id': id, 'content_type': contentType, 'size': size, 'sha256': sha256};
}

class OutboxItem {
  OutboxItem({
    required this.id, required this.kind, required this.tripId, this.baseVersion, Json? data, this.photo,
    this.status = OutboxStatus.queued, this.error, this.rebased = false, this.employeeId, DateTime? createdAt,
  }) : data = data ?? {}, createdAt = createdAt ?? DateTime.now();

  factory OutboxItem.fromJson(Json j) => OutboxItem(
    id: j['id'] as String, kind: OutboxKind.values.byName(j['kind'] as String), tripId: j['trip_id'] as String,
    baseVersion: j['base_version'] as int?, data: (j['data'] as Json?) ?? {},
    photo: j['photo'] == null ? null : OutboxPhoto.fromJson(j['photo'] as Json),
    status: OutboxStatus.values.byName(j['status'] as String), error: j['error'] as String?,
    rebased: j['rebased'] as bool? ?? false, employeeId: j['employee_id'] as String?, createdAt: DateTime.parse(j['created_at'] as String));

  final String id, tripId;
  String? employeeId;
  final OutboxKind kind;
  final DateTime createdAt;
  int? baseVersion;
  Json data;
  OutboxPhoto? photo;
  OutboxStatus status;
  String? error;
  bool rebased;

  bool get isEdit => kind == OutboxKind.update || kind == OutboxKind.expense;
  Json get fields => (data['fields'] as Json?) ?? {};
  String? get phase => switch (kind) {
    OutboxKind.start => 'DEPARTURE',
    OutboxKind.finish => 'ARRIVAL',
    OutboxKind.replace => data['phase'] as String?,
    _ => null,
  };
  /// 이 요청이 성공하면 운행이 갖게 되는 version
  int get nextVersion => kind == OutboxKind.start ? 1 : (baseVersion ?? 0) + 1;

  Json toJson() => {
    'id': id, 'kind': kind.name, 'trip_id': tripId, 'employee_id': employeeId, 'base_version': baseVersion, 'data': data, 'photo': photo?.toJson(),
    'status': status.name, 'error': error, 'rebased': rebased, 'created_at': createdAt.toIso8601String()};
}

class OutboxData {
  const OutboxData({this.items = const [], this.loaded = false, this.sending = false});
  final List<OutboxItem> items;
  final bool loaded, sending;

  List<OutboxItem> forTrip(String tripId) => [for (final i in items) if (i.tripId == tripId) i];
  /// 아직 서버에 올리지 못한 사진(가장 최근 것)
  OutboxItem? photoItem(String tripId, String phase) =>
      items.where((i) => i.tripId == tripId && i.photo != null && i.phase == phase).lastOrNull;
  Map<String, dynamic>? pendingFields(String tripId) {
    final merged = <String, dynamic>{};
    for (final i in items) {
      if (i.tripId == tripId && i.kind == OutboxKind.update && i.status == OutboxStatus.queued) merged.addAll(i.fields);
    }
    return merged.isEmpty ? null : merged;
  }
  Map<String, dynamic>? pendingExpense(String tripId) {
    final merged = <String, dynamic>{};
    for (final i in items) {
      if (i.tripId == tripId && i.kind == OutboxKind.expense && i.status == OutboxStatus.queued) merged.addAll(i.fields);
    }
    return merged.isEmpty ? null : merged;
  }
  bool hasPhotoFor(String tripId) => items.any((i) => i.tripId == tripId && i.photo != null);
  List<OutboxItem> problems([String? tripId]) => [
    for (final i in items) if (i.status != OutboxStatus.queued && (tripId == null || i.tripId == tripId)) i];
}

/// 운행 요청과 원본 사진을 기기에 먼저 저장하고 만든 순서대로 보낸다.
class OutboxController extends Notifier<OutboxData> {
  static const _uuid = Uuid();
  final _known = <String, int>{};
  List<OutboxItem> _allItems = [];
  String? _employeeId;
  final _ready = Completer<void>();
  Directory? _dir;
  Future<void>? _running;
  bool _again = false, _disposed = false;
  String? _inFlight;
  Timer? _retry;

  Future<void> get ready => _ready.future;
  bool get hasPendingRecords => _allItems.isNotEmpty;

  @override
  OutboxData build() {
    _employeeId = ref.read(sessionProvider)?.employeeId;
    final initialEmployee = _employeeId;
    ref.listen(sessionProvider.select((session) => session?.employeeId), (_, next) {
      _employeeId = next;
      _known.clear();
      if (state.loaded) _publish();
      unawaited(drain());
    });
    ref.listen(serverUrlProvider, (prev, next) {
      if (prev != null && prev != next) unawaited(drain());
    });
    ref.onDispose(() {
      _disposed = true;
      _retry?.cancel();
    });
    Future.microtask(() => _load(initialEmployee));
    return const OutboxData();
  }

  Future<void> _load(String? initialEmployee) async {
    try {
      final dir = await ref.read(outboxDirectoryProvider)();
      Directory('${dir.path}/photos').createSync(recursive: true);
      _dir = dir;
      final file = File('${dir.path}/queue.json');
      final items = <OutboxItem>[];
      var migrated = false;
      if (file.existsSync()) {
        try {
          for (final j in (jsonDecode(file.readAsStringSync()) as Json)['items'] as List) {
            final item = OutboxItem.fromJson(j as Json);
            if (!j.containsKey('employee_id')) {
              item.employeeId = initialEmployee;
              migrated = true;
            }
            items.add(item);
          }
        } on FormatException {
          // 깨진 대기열 파일은 읽을 수 없다. 사진 파일은 그대로 남는다.
          migrated = false;
        }
      }
      if (_disposed) return;
      _allItems = items;
      _publish(loaded: true);
      if (migrated) _save();
    } finally {
      if (!_ready.isCompleted) _ready.complete();
    }
    unawaited(drain());
  }

  void _save() {
    final dir = _dir;
    if (dir == null) return;
    final tmp = File('${dir.path}/queue.json.tmp');
    tmp.writeAsStringSync(jsonEncode({'items': [for (final i in _allItems) i.toJson()]}), flush: true);
    tmp.renameSync('${dir.path}/queue.json');
  }

  void _commit(List<OutboxItem> items) {
    if (_disposed) return;
    for (final item in items) {
      item.employeeId ??= _employeeId;
    }
    _allItems = [..._allItems.where((item) => item.employeeId != _employeeId), ...items];
    _publish();
    _save();
  }

  void _publish({bool? loaded}) {
    state = OutboxData(
      items: List.unmodifiable(_allItems.where((item) => _employeeId != null && item.employeeId == _employeeId)),
      loaded: loaded ?? state.loaded,
      sending: state.sending,
    );
  }

  void _touch() {
    if (!_disposed) {
      _publish();
      _save();
    }
  }

  // ───────── 넣기 ─────────

  OutboxPhoto _storePhoto(String sourcePath) {
    final source = File(sourcePath);
    final bytes = source.readAsBytesSync();
    if (bytes.isEmpty) throw const PhotoRejected('사진을 읽지 못했습니다');
    if (bytes.length > maxPhotoBytes) throw const PhotoRejected('사진이 15MB를 넘어 올릴 수 없습니다');
    final id = _uuid.v4();
    final ext = sourcePath.contains('.') ? sourcePath.substring(sourcePath.lastIndexOf('.')).toLowerCase() : '.jpg';
    final target = File('${_dir!.path}/photos/$id$ext')..writeAsBytesSync(bytes, flush: true);
    return OutboxPhoto(
      id: id, contentType: _contentType(ext), size: bytes.length, sha256: sha256.convert(bytes).toString(), path: target.path);
  }

  static String _contentType(String ext) => switch (ext) {
    '.png' => 'image/png',
    '.heic' => 'image/heic',
    '.heif' => 'image/heif',
    '.webp' => 'image/webp',
    _ => 'image/jpeg',
  };

  void _deleteFile(OutboxPhoto? photo) {
    if (photo == null) return;
    final file = File(photo.path);
    if (file.existsSync()) file.deleteSync();
  }

  /// 사용자가 보던 version을 이어 쓴다. 앞선 요청이 남아 있으면 그 요청이 성공한 뒤의 값이다.
  int _nextBase(String tripId, int? seen) {
    final queued = state.items.where((i) => i.tripId == tripId && i.status == OutboxStatus.queued);
    if (queued.isNotEmpty) return queued.last.nextVersion;
    final base = max(seen ?? 0, _known[tripId] ?? 0);
    return base == 0 ? 1 : base;
  }

  int? knownVersion(String tripId) => _known[tripId];

  /// 출발 사진으로 운행을 만든다. 서버에 닿기 전에도 운행 id를 돌려준다.
  Future<String> enqueueStart({required Vehicle vehicle, required String sourcePath, String? reservationId}) async {
    await ready;
    final photo = _storePhoto(sourcePath);
    final tripId = _uuid.v4();
    _commit([...state.items, OutboxItem(
      id: _uuid.v4(), kind: OutboxKind.start, tripId: tripId, photo: photo,
      data: {
        'vehicle': {'id': vehicle.id, 'kind': vehicle.kind, 'plate_no': vehicle.plateNo, 'model': vehicle.model, 'current_odo_km': vehicle.currentOdoKm},
        'started_at': toIso(DateTime.now()), 'reservation_id': reservationId})]);
    unawaited(drain());
    return tripId;
  }

  /// 출발·도착 사진을 넣는다. 아직 보내지 않은 사진이면 바꿔 끼우고, 등록된 사진이면 재촬영으로 보낸다.
  Future<void> enqueuePhoto({
    required String tripId, required String phase, required String sourcePath, int? serverVersion, bool serverHasPhoto = false,
  }) async {
    await ready;
    final photo = _storePhoto(sourcePath);
    final pending = state.items.where((i) =>
      i.tripId == tripId && i.phase == phase && i.photo != null && i.status == OutboxStatus.queued && i.id != _inFlight &&
      (i.kind == OutboxKind.start || i.kind == OutboxKind.finish)).lastOrNull;
    if (pending != null) {
      _deleteFile(pending.photo);
      pending.photo = photo;
      pending.error = null;
      _touch();
    } else {
      final registered = serverHasPhoto || phase == 'DEPARTURE' ||
          state.items.any((i) => i.tripId == tripId && i.kind == OutboxKind.finish && i.status != OutboxStatus.rejected);
      final item = registered
          ? OutboxItem(id: _uuid.v4(), kind: OutboxKind.replace, tripId: tripId, data: {'phase': phase}, photo: photo)
          : OutboxItem(id: _uuid.v4(), kind: OutboxKind.finish, tripId: tripId, data: {'ended_at': toIso(DateTime.now())}, photo: photo);
      item.baseVersion = _nextBase(tripId, serverVersion);
      _commit([...state.items, item]);
    }
    unawaited(drain());
  }

  /// 영수증 사진으로 주유를 만든다. 돌려주는 값은 주유 id다.
  Future<String> enqueueRefuel({required String tripId, required String sourcePath, int? serverVersion}) async {
    await ready;
    final photo = _storePhoto(sourcePath);
    _commit([...state.items, OutboxItem(
      id: _uuid.v4(), kind: OutboxKind.refuel, tripId: tripId, photo: photo, baseVersion: _nextBase(tripId, serverVersion))]);
    unawaited(drain());
    return photo.id;
  }

  Future<void> enqueueUpdate(String tripId, Json fields, {int? serverVersion, Json? project}) =>
      _enqueueFields(OutboxKind.update, tripId, fields, serverVersion, project);

  Future<void> enqueueExpense(String tripId, Json fields, {int? serverVersion}) =>
      _enqueueFields(OutboxKind.expense, tripId, fields, serverVersion, null);

  Future<void> _enqueueFields(OutboxKind kind, String tripId, Json fields, int? serverVersion, Json? project) async {
    await ready;
    if (fields.isEmpty) return;
    final last = state.items.where((i) => i.tripId == tripId).lastOrNull;
    if (last != null && last.kind == kind && last.status == OutboxStatus.queued && last.id != _inFlight) {
      // 같은 version 위의 연속 입력은 하나로 합친다. 자동 저장마다 version이 늘지 않는다.
      last.data['fields'] = {...last.fields, ...fields};
      if (project != null) last.data['project'] = project;
      last.error = null;
      _touch();
    } else {
      _commit([...state.items, OutboxItem(
        id: _uuid.v4(), kind: kind, tripId: tripId, baseVersion: _nextBase(tripId, serverVersion),
        data: {'fields': fields, 'project': ?project})]);
    }
    unawaited(drain());
  }

  // ───────── 사용자 조치 ─────────

  void discard(String itemId) {
    final item = state.items.where((i) => i.id == itemId).firstOrNull;
    if (item == null || item.id == _inFlight) return;
    _deleteFile(item.photo);
    _commit([...state.items.where((i) => i.id != itemId)]);
    unawaited(drain());
  }

  void retry(String itemId) {
    final item = state.items.where((i) => i.id == itemId).firstOrNull;
    if (item == null) return;
    item.status = OutboxStatus.queued;
    item.error = null;
    _touch();
    unawaited(drain());
  }

  /// 비교 화면의 결과. [mine]에 든 항목만 내 입력으로 다시 보낸다.
  void resolveConflict(String itemId, {required Set<String> mine, required int serverVersion}) {
    final item = state.items.where((i) => i.id == itemId).firstOrNull;
    if (item == null) return;
    _known[item.tripId] = max(_known[item.tripId] ?? 0, serverVersion);
    if (item.isEdit) {
      final kept = {for (final e in item.fields.entries) if (mine.contains(e.key)) e.key: e.value};
      if (kept.isEmpty) {
        _commit([...state.items.where((i) => i.id != itemId)]);
        return;
      }
      item.data['fields'] = kept;
    }
    final others = state.items.where((i) => i.tripId == item.tripId && i.status == OutboxStatus.queued && i.id != itemId);
    item
      ..baseVersion = others.isEmpty ? serverVersion : max(others.last.nextVersion, serverVersion)
      ..status = OutboxStatus.queued
      ..error = null
      ..rebased = true;
    _commit([...state.items.where((i) => i.id != itemId), item]);
    unawaited(drain());
  }

  // ───────── 보내기 ─────────

  Future<void> drain() {
    if (_running != null) {
      _again = true;
      return _running!;
    }
    return _running = _run().whenComplete(() => _running = null);
  }

  Future<void> _run() async {
    if (!state.loaded) return;
    _retry?.cancel();
    var transient = false;
    do {
      _again = false;
      if (_next() == null) break;
      final employee = _employeeId;
      if (employee == null) break;
      _setSending(true);
      try {
        await ref.read(sessionProvider.notifier).renewIfExpired();
      } on OfflineException {
        transient = true;
        break;
      } on ApiException {
        // 세션을 새로 받지 못해도 기존 토큰으로 먼저 시도한다.
      }
      while (!_disposed && _employeeId == employee) {
        final item = _next();
        if (item == null) break;
        if (!await _sendOne(item)) {
          transient = true;
          break;
        }
      }
    } while (_again && !transient);
    if (_disposed) return;
    _setSending(false);
    final interval = ref.read(outboxRetryProvider);
    if (!_disposed && (transient || state.items.any((i) => i.status == OutboxStatus.queued && i.error != null)) && interval != null) {
      _retry = Timer(interval, () => unawaited(drain()));
    }
  }

  void _setSending(bool value) {
    if (_disposed || state.sending == value) return;
    state = OutboxData(items: state.items, loaded: state.loaded, sending: value);
  }

  /// 같은 운행에서 거절된 항목 뒤의 요청은 보내지 않는다.
  OutboxItem? _next() {
    if (_disposed) return null;
    final blocked = <String>{};
    for (final i in state.items) {
      if (blocked.contains(i.tripId)) continue;
      if (i.status == OutboxStatus.rejected) {
        blocked.add(i.tripId);
      } else if (i.status == OutboxStatus.queued) {
        return i;
      }
    }
    return null;
  }

  /// 다시 시도할 수 있는 사유(연결 없음, 서버 오류)면 false
  Future<bool> _sendOne(OutboxItem item) async {
    _inFlight = item.id;
    try {
      final api = ref.read(apiProvider);
      final version = await _perform(api, item);
      _known[item.tripId] = max(_known[item.tripId] ?? 0, version);
      _complete(item, version);
      return true;
    } on OfflineException catch (e) {
      item.error = e.toString();
      _touch();
      return false;
    } on _Rejected catch (e) {
      _reject(item, e.message);
      return true;
    } on ApiException catch (e) {
      if (e.status >= 500 || e.status == 401) {
        item.error = e.toString();
        _touch();
        return false;
      }
      if (e.isVersionConflict && item.employeeId == _employeeId) return await _onConflict(api: ref.read(apiProvider), item: item);
      if (item.employeeId != _employeeId) return false;
      if (item.kind == OutboxKind.start && _exclusiveCodes.contains(e.code)) {
        _dropTrip(item, e);
        return true;
      }
      _reject(item, e.toString());
      return true;
    } finally {
      _inFlight = null;
    }
  }

  /// 이미 사용 중이거나 예약된 차량이라 시작하지 못한 운행. 대기열과 로컬 운행을 지우고 안내를 올린다.
  void _dropTrip(OutboxItem start, ApiException e) {
    if (_disposed) return;
    for (final item in _allItems.where((i) => i.tripId == start.tripId)) {
      _deleteFile(item.photo);
    }
    _allItems = [..._allItems.where((i) => i.tripId != start.tripId)];
    _known.remove(start.tripId);
    _touch();
    ref.read(startRefusalsProvider.notifier).add(StartRefusal(code: e.code, message: e.toString(), tripId: start.tripId));
  }

  void _reject(OutboxItem item, String message) {
    item
      ..status = OutboxStatus.rejected
      ..error = message;
    _touch();
  }

  Future<int> _perform(ApiClient api, OutboxItem item) {
    final base = item.baseVersion;
    switch (item.kind) {
      case OutboxKind.start:
        return _withUpload(api, item, () async => await api.post('/v1/trips', {
          'id': item.tripId, 'vehicle_id': (item.data['vehicle'] as Json)['id'], 'started_at': item.data['started_at'],
          'photo': item.photo!.toRequest(), 'reservation_id': ?item.data['reservation_id'],
        }) as Json, (res) => (res['trip'] as Json)['version'] as int);
      case OutboxKind.finish:
        return _withUpload(api, item, () async => await api.post('/v1/trips/${item.tripId}/arrival', {
          'version': base, 'photo': item.photo!.toRequest(), 'ended_at': item.data['ended_at'],
        }) as Json, (res) => (res['trip'] as Json)['version'] as int);
      case OutboxKind.replace:
        return _withUpload(api, item, () async => await api.put('/v1/trips/${item.tripId}/photos/${item.data['phase']}', {
          'version': base, 'photo': item.photo!.toRequest(),
        }) as Json, (res) => (res['trip'] as Json)['version'] as int);
      case OutboxKind.refuel:
        return _withUpload(api, item, () async => await api.post('/v1/trips/${item.tripId}/refuels', {
          'id': item.photo!.id, 'version': base, 'receipt': item.photo!.toRequest(),
        }) as Json, (res) => (res['refuel'] as Json)['trip_version'] as int);
      case OutboxKind.update:
        return api.patch('/v1/trips/${item.tripId}', {'version': base, ...item.fields}).then((r) => (r as Json)['version'] as int);
      case OutboxKind.expense:
        return api.patch('/v1/trips/${item.tripId}/expense', {'version': base, ...item.fields}).then((r) => (r as Json)['version'] as int);
    }
  }

  /// 등록 요청 → 원본 PUT. 주소가 만료됐으면(403) 같은 등록 요청을 다시 보내 새 주소를 받는다.
  Future<int> _withUpload(ApiClient api, OutboxItem item, Future<Json> Function() request, int Function(Json) versionOf) async {
    for (var attempt = 0;; attempt++) {
      final res = await request();
      final upload = res['upload'] as Json?;
      final version = versionOf(res);
      if (upload == null) return version;
      final file = File(item.photo!.path);
      if (!file.existsSync()) throw const _Rejected('사진 파일을 찾지 못했습니다');
      try {
        await api.uploadOriginal(upload, file.readAsBytesSync());
        return version;
      } on ApiException catch (e) {
        if (e.status == 403 && attempt < 2) continue;
        rethrow;
      }
    }
  }

  void _complete(OutboxItem item, int version) {
    if (_disposed) return;
    final items = [..._allItems];
    final index = items.indexWhere((i) => i.id == item.id);
    if (index < 0) return;
    items.removeAt(index);
    _deleteFile(item.photo);
    // 내 요청보다 version이 더 올라갔으면 응답이 유실된 사이 다른 사람이 고친 것이다.
    if (version > item.nextVersion) _rebase(items, item, index, version);
    _allItems = items;
    _touch();
  }

  /// [from] 뒤의 같은 운행 요청을 새 version 위에 다시 이어 붙인다. 입력(수정)은 비교 화면으로 보낸다.
  void _rebase(List<OutboxItem> items, OutboxItem previous, int from, int version) {
    var running = version;
    for (var i = from; i < items.length; i++) {
      final item = items[i];
      if (item.employeeId != previous.employeeId || item.tripId != previous.tripId || item.status != OutboxStatus.queued) continue;
      if (item.isEdit) {
        item
          ..status = OutboxStatus.conflict
          ..error = '다른 사람이 먼저 바꿨습니다';
      } else {
        item.baseVersion = running++;
      }
    }
  }

  Future<bool> _onConflict({required ApiClient api, required OutboxItem item}) async {
    final Trip latest;
    try {
      latest = Trip.fromJson(await api.get('/v1/trips/${item.tripId}') as Json);
    } on OfflineException catch (e) {
      item.error = e.toString();
      _touch();
      return false;
    } on ApiException catch (e) {
      if (e.status >= 500) {
        item.error = e.toString();
        _touch();
        return false;
      }
      _reject(item, e.toString());
      return true;
    }
    _known[item.tripId] = max(_known[item.tripId] ?? 0, latest.version);
    // 응답만 유실됐을 뿐 내 요청이 이미 적용된 경우: 다음 version이고 보낸 값이 모두 들어 있다.
    if (item.isEdit && latest.version == item.nextVersion && tripMatches(latest, item)) {
      _complete(item, latest.version);
      return true;
    }
    if (_disposed) return false;
    final items = [..._allItems];
    final index = items.indexWhere((i) => i.id == item.id);
    if (!item.isEdit && !item.rebased) {
      item
        ..baseVersion = latest.version
        ..rebased = true;
      _rebase(items, item, index + 1, latest.version + 1);
    } else {
      item
        ..status = OutboxStatus.conflict
        ..error = '다른 사람이 먼저 바꿨습니다';
      _rebase(items, item, index + 1, latest.version);
    }
    _allItems = items;
    _touch();
    return true;
  }
}

class _Rejected implements Exception {
  const _Rejected(this.message);
  final String message;
}

final outboxProvider = NotifierProvider<OutboxController, OutboxData>(OutboxController.new);

/// 운행 시작이 "이미 사용 중·예약된 차량"으로 거절된 사실. 화면이 안내하고 처음 화면으로 돌아간 뒤 지운다.
class StartRefusal {
  const StartRefusal({required this.code, required this.message, required this.tripId});
  final String code, message, tripId;
  String get title => code == 'VEHICLE_RESERVED' ? '예약된 차량입니다' : '이미 사용 중인 차량입니다';
}

class StartRefusals extends Notifier<List<StartRefusal>> {
  @override
  List<StartRefusal> build() => const [];
  final _refusedTrips = <String>{};
  /// 이미 거절돼 지워진 운행이면 그 화면을 열지 않는다.
  bool wasRefused(String tripId) => _refusedTrips.contains(tripId);
  void add(StartRefusal refusal) {
    _refusedTrips.add(refusal.tripId);
    state = [...state, refusal];
  }
  StartRefusal? take() {
    if (state.isEmpty) return null;
    final first = state.first;
    state = state.sublist(1);
    return first;
  }
}

final startRefusalsProvider = NotifierProvider<StartRefusals, List<StartRefusal>>(StartRefusals.new);

const _exclusiveCodes = {'VEHICLE_IN_USE', 'VEHICLE_RESERVED', 'INVALID_STATE'};

// ───────── 항목 비교 ─────────

const tripFieldLabels = <String, String>{
  'origin': '출발지', 'waypoints': '경유지', 'destination': '목적지', 'project_id': '프로젝트', 'document_no': '업무 문서번호',
  'started_at': '출발 일시', 'ended_at': '도착 일시', 'departure_odo_km': '출발 ODO', 'arrival_odo_km': '도착 ODO',
  'account': '비용 계정', 'sub_account': '세부계정', 'fuel_cost': '유류비', 'toll': '통행료',
};

/// 서버 운행의 해당 항목 값을 화면 문자열로. 비교와 일치 검사에 같이 쓴다.
String? tripFieldText(Trip trip, OutboxItem item, String key) {
  if (item.kind == OutboxKind.expense) {
    final v = trip.expense?[key];
    return v == null ? null : '$v';
  }
  return switch (key) {
    'origin' => trip.origin,
    'destination' => trip.destination,
    'document_no' => trip.documentNo,
    'project_id' => trip.project?.id,
    'waypoints' => trip.waypoints.isEmpty ? null : trip.waypoints.join(' / '),
    'started_at' => toIso(trip.startedAt),
    'ended_at' => trip.endedAt == null ? null : toIso(trip.endedAt!),
    'departure_odo_km' => trip.departureOdoKm?.toString(),
    'arrival_odo_km' => trip.arrivalOdoKm?.toString(),
    _ => null,
  };
}

String? fieldValueText(Object? value, String key) {
  if (value == null) return null;
  if (key == 'waypoints') return (value as List).isEmpty ? null : value.join(' / ');
  if (key == 'started_at' || key == 'ended_at') return toIso(DateTime.parse(value as String));
  return '$value';
}

bool tripMatches(Trip trip, OutboxItem item) {
  for (final e in item.fields.entries) {
    if (tripFieldText(trip, item, e.key) != fieldValueText(e.value, e.key)) return false;
  }
  return true;
}
