import 'dart:convert';
import 'dart:io';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:image_picker/image_picker.dart';

import '../../core/api.dart';
import '../../core/format.dart';
import '../../core/models.dart';
import '../../core/selected_vehicle.dart';
import '../../core/session.dart';
import 'outbox.dart';

// ───────── 사진 선택 ─────────

enum PhotoSource { camera, gallery }

abstract interface class PhotoPicker {
  /// 고른 사진의 경로. 취소하면 null. 크기·화질을 줄이지 않아 원본과 EXIF가 그대로 남는다.
  Future<String?> pick(PhotoSource source);

  /// Android에서 카메라 앱이 떠 있는 동안 앱이 종료된 경우 돌아온 사진
  Future<String?> recoverLost();
}

class DevicePhotoPicker implements PhotoPicker {
  final _picker = ImagePicker();

  @override
  Future<String?> pick(PhotoSource source) async =>
      (await _picker.pickImage(source: source == PhotoSource.camera ? ImageSource.camera : ImageSource.gallery))?.path;

  @override
  Future<String?> recoverLost() async {
    if (!Platform.isAndroid) return null;
    final lost = await _picker.retrieveLostData();
    if (lost.isEmpty) return null;
    return (lost.file ?? lost.files?.firstOrNull)?.path;
  }
}

final photoPickerProvider = Provider<PhotoPicker>((_) => DevicePhotoPicker());

/// 사진을 고르는 동안 앱이 죽어도 어느 작업이었는지 알 수 있게 의도를 먼저 적어 둔다.
class TripCapture {
  TripCapture(this.ref);
  final WidgetRef ref;
  static const _intentKey = 'trip_pick_intent';

  Future<String?> _pick(PhotoSource source, Json intent) async {
    final prefs = ref.read(preferencesProvider);
    await prefs.setString(_intentKey, jsonEncode(intent));
    try {
      return await ref.read(photoPickerProvider).pick(source);
    } finally {
      await prefs.remove(_intentKey);
    }
  }

  /// 출발 사진으로 운행을 만든다. 돌려주는 값은 운행 id(취소하면 null).
  Future<String?> start(Vehicle vehicle, PhotoSource source, {String? reservationId}) async {
    final path = await _pick(source, {'action': 'start', 'vehicle_id': vehicle.id, 'reservation_id': reservationId});
    if (path == null) return null;
    return _enqueueStart(vehicle, path, reservationId);
  }

  Future<String> _enqueueStart(Vehicle vehicle, String path, String? reservationId) async {
    final id = await ref.read(outboxProvider.notifier).enqueueStart(vehicle: vehicle, sourcePath: path, reservationId: reservationId);
    await ref.read(selectedVehicleProvider.notifier).select(vehicle.id);
    return id;
  }

  /// 출발·도착 사진을 넣거나 바꾼다.
  Future<bool> photo({
    required String tripId, required String phase, required PhotoSource source, int? serverVersion, bool serverHasPhoto = false,
  }) async {
    final path = await _pick(source, {
      'action': 'photo', 'trip_id': tripId, 'phase': phase, 'server_version': serverVersion, 'server_has_photo': serverHasPhoto});
    if (path == null) return false;
    await ref.read(outboxProvider.notifier).enqueuePhoto(
      tripId: tripId, phase: phase, sourcePath: path, serverVersion: serverVersion, serverHasPhoto: serverHasPhoto);
    return true;
  }

  Future<bool> receipt({required String tripId, required PhotoSource source, int? serverVersion}) async {
    final path = await _pick(source, {'action': 'receipt', 'trip_id': tripId, 'server_version': serverVersion});
    if (path == null) return false;
    await ref.read(outboxProvider.notifier).enqueueRefuel(tripId: tripId, sourcePath: path, serverVersion: serverVersion);
    return true;
  }

  /// 앱이 죽었다 돌아왔을 때 잃어버린 사진을 원래 하려던 작업에 넣는다. 열어 볼 운행 id를 돌려준다.
  Future<String?> recoverLost() async {
    final prefs = ref.read(preferencesProvider);
    final raw = prefs.getString(_intentKey);
    final path = await ref.read(photoPickerProvider).recoverLost();
    if (raw == null) return null;
    await prefs.remove(_intentKey);
    if (path == null) return null;
    final intent = jsonDecode(raw) as Json;
    final outbox = ref.read(outboxProvider.notifier);
    switch (intent['action']) {
      case 'start':
        final vehicles = await ref.read(vehiclesProvider.future);
        final vehicle = vehicles.where((v) => v.id == intent['vehicle_id']).firstOrNull;
        if (vehicle == null) return null;
        return _enqueueStart(vehicle, path, intent['reservation_id'] as String?);
      case 'photo':
        await outbox.enqueuePhoto(
          tripId: intent['trip_id'] as String, phase: intent['phase'] as String, sourcePath: path,
          serverVersion: intent['server_version'] as int?, serverHasPhoto: intent['server_has_photo'] as bool? ?? false);
        return intent['trip_id'] as String;
      case 'receipt':
        await outbox.enqueueRefuel(tripId: intent['trip_id'] as String, sourcePath: path, serverVersion: intent['server_version'] as int?);
        return intent['trip_id'] as String;
    }
    return null;
  }
}

// ───────── 서버 조회 ─────────

/// 내 운행 최신순. 홈은 여기서 진행 중이거나 입력이 남은 운행만 고른다.
final tripListProvider = FutureProvider.autoDispose<List<Trip>>((ref) async {
  final res = await ref.watch(apiProvider).get('/v1/trips', {'sort': 'newest', 'page_size': '30'}) as Json;
  return [for (final j in res['items'] as List) Trip.fromJson(j as Json)];
}, retry: (_, _) => null);

/// 지금 시간대의 내 예약 차량 id. 예약이 없거나 조회하지 못하면 null.
final reservationVehicleProvider = FutureProvider.autoDispose<String?>((ref) async {
  final now = DateTime.now();
  try {
    final rows = await ref.watch(apiProvider).get('/v1/reservations', {
      'from': toIso(now), 'to': toIso(now.add(const Duration(minutes: 1))), 'mine': 'true'}) as List;
    final current = rows.cast<Json>().where((r) => r['status'] == 'CONFIRMED').firstOrNull;
    return current == null ? null : (current['vehicle'] as Json)['id'] as String;
  } on ApiException {
    return null;
  } on OfflineException {
    return null;
  }
}, retry: (_, _) => null);

/// 이 앱을 연 뒤 사용자가 직접 고른 차량. 예약 차량보다 우선한다.
class ManualVehicle extends Notifier<String?> {
  @override
  String? build() {
    ref.watch(sessionProvider.select((session) => session?.employeeId));
    return null;
  }
  void choose(String id) => state = id;
  void clear() => state = null;
}

final manualVehicleProvider = NotifierProvider<ManualVehicle, String?>(ManualVehicle.new);

/// 이동 단계에 들어간 운행 id를 기기에 보관한다. 완료·취소된 운행 id는 정리한다.
class MovingTripsNotifier extends Notifier<Set<String>> {
  static const _key = 'moving_trip_ids';

  @override
  Set<String> build() {
    ref.watch(sessionProvider.select((session) => session?.employeeId));
    final prefs = ref.watch(preferencesProvider);
    return (prefs.getStringList(_key) ?? const <String>[]).toSet();
  }

  Future<void> markMoving(String tripId) async {
    if (state.contains(tripId)) return;
    final next = {...state, tripId};
    state = next;
    await ref.read(preferencesProvider).setStringList(_key, next.toList());
  }

  Future<void> unmarkMoving(String tripId) async {
    if (!state.contains(tripId)) return;
    final next = {...state}..remove(tripId);
    state = next;
    await ref.read(preferencesProvider).setStringList(_key, next.toList());
  }

  Future<void> prune(Iterable<Trip> trips) async {
    if (state.isEmpty) return;
    final finished = {
      for (final t in trips)
        if (!t.inProgress || t.status == 'CANCELLED' || t.confirmed) t.id,
    };
    if (!state.any(finished.contains)) return;
    final next = state.where((id) => !finished.contains(id)).toSet();
    state = next;
    await ref.read(preferencesProvider).setStringList(_key, next.toList());
  }
}

final movingTripsProvider = NotifierProvider<MovingTripsNotifier, Set<String>>(MovingTripsNotifier.new);

final projectsProvider = FutureProvider.autoDispose.family<List<Project>, String>((ref, query) async {
  final trimmed = query.trim();
  final rows = await ref.watch(apiProvider).get('/v1/projects', {'q': trimmed.length < 2 ? null : trimmed}) as List;
  return [for (final r in rows) Project.fromJson(r as Json)];
}, retry: (_, _) => null);

final expenseCategoriesProvider = FutureProvider.autoDispose<List<ExpenseCategory>>((ref) async {
  final rows = await ref.watch(apiProvider).get('/v1/expense-categories') as List;
  return [for (final r in rows) ExpenseCategory.fromJson(r as Json)];
}, retry: (_, _) => null);

/// 직전 운행의 목적지. 이번 운행의 출발지 기본값이다.
final lastDestinationProvider = FutureProvider.autoDispose.family<String?, String>((ref, tripId) async {
  try {
    final res = await ref.watch(apiProvider).get('/v1/trips', {'sort': 'newest', 'page_size': '10'}) as Json;
    for (final j in res['items'] as List) {
      final trip = Trip.fromJson(j as Json);
      if (trip.id != tripId && trip.status != 'CANCELLED' && (trip.destination ?? '').isNotEmpty) return trip.destination;
    }
  } on ApiException {
    return null;
  } on OfflineException {
    return null;
  }
  return null;
}, retry: (_, _) => null);
