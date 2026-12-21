import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api.dart';
import '../../core/format.dart';
import '../../core/models.dart';
import '../../core/session.dart';
import '../../core/theme.dart';
import '../../core/widgets.dart';
import 'outbox.dart';
import 'outbox_widgets.dart';
import 'refuel_section.dart';
import 'trip_support.dart';

const _departure = 'DEPARTURE', _arrival = 'ARRIVAL';

enum _TripStage {
  route(1),
  moving(2),
  arrival(3);

  const _TripStage(this.stepIndex);
  final int stepIndex;
}

class TripDetailScreen extends ConsumerStatefulWidget {
  const TripDetailScreen({super.key, required this.tripId});
  final String tripId;

  @override
  ConsumerState<TripDetailScreen> createState() => _TripDetailScreenState();
}

class _TripDetailScreenState extends ConsumerState<TripDetailScreen> with WidgetsBindingObserver {
  final _origin = TextEditingController();
  final _destination = TextEditingController();
  final _document = TextEditingController();
  final _departureOdo = TextEditingController();
  final _arrivalOdo = TextEditingController();
  final _fuel = TextEditingController();
  final _toll = TextEditingController();
  final _waypoints = <TextEditingController>[];
  final _dirty = <String>{};
  final _replacedPhotoId = <String, String>{};

  late final OutboxController _outbox;
  Trip? _trip;
  Object? _error;
  bool _loaded = false;
  Project? _project;
  String? _account, _subAccount;
  bool _editDeparture = false, _editArrival = false;
  bool _originDefaulted = false, _pollStopped = false;
  Duration _pollElapsed = Duration.zero;
  Timer? _poll, _save;

  String get _id => widget.tripId;

  @override
  void initState() {
    super.initState();
    _outbox = ref.read(outboxProvider.notifier);
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _outbox.drain();
      _load();
    });
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _poll?.cancel();
    _save?.cancel();
    if (_dirty.isNotEmpty) unawaited(_flush());
    unawaited(_outbox.drain());
    for (final c in [_origin, _destination, _document, _departureOdo, _arrivalOdo, _fuel, _toll, ..._waypoints]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      _outbox.drain();
      _load(silent: true);
    }
  }

  // ───────── 값 ─────────

  OutboxData get _queue => ref.read(outboxProvider);
  OutboxItem? get _startItem => _queue.forTrip(_id).where((i) => i.kind == OutboxKind.start).firstOrNull;
  Vehicle? get _vehicle => _trip?.vehicle ?? (_startItem == null ? null : Vehicle.fromJson(_startItem!.data['vehicle'] as Json));
  bool get _personal => _vehicle?.isPersonal ?? false;
  bool get _readOnly => _trip?.confirmed ?? false;
  int? get _version => _trip?.version;

  bool get _arrivalRegistered =>
      _trip?.photo(_arrival) != null || _queue.photoItem(_id, _arrival) != null || (_trip != null && !_trip!.inProgress);

  Map<String, dynamic> get _pending => _queue.pendingFields(_id) ?? const {};
  Map<String, dynamic> get _pendingExpense => _queue.pendingExpense(_id) ?? const {};

  int? _odo(String key) {
    final controller = key == 'departure_odo_km' ? _departureOdo : _arrivalOdo;
    if (_dirty.contains(key)) return int.tryParse(controller.text);
    if (_pending.containsKey(key)) return _pending[key] as int?;
    return key == 'departure_odo_km' ? _trip?.departureOdoKm : _trip?.arrivalOdoKm;
  }

  DateTime? _time(String key) {
    final pending = _pending[key];
    if (pending != null) return DateTime.parse(pending as String).toLocal();
    if (key == 'started_at') {
      final local = _startItem?.data['started_at'] as String?;
      return _trip?.startedAt ?? (local == null ? null : DateTime.parse(local).toLocal());
    }
    final queued = _queue.forTrip(_id).where((i) => i.kind == OutboxKind.finish).firstOrNull?.data['ended_at'] as String?;
    return _trip?.endedAt ?? (queued == null ? null : DateTime.parse(queued).toLocal());
  }

  /// 서버 값 위에 아직 보내지 않은 입력을 얹어 칸을 채운다. 사용자가 고치는 중인 칸은 건드리지 않는다.
  void _sync() {
    final trip = _trip;
    void text(String key, TextEditingController c, String? server) {
      if (_dirty.contains(key)) return;
      final value = _pending.containsKey(key) ? _pending[key] as String? : server;
      if (c.text != (value ?? '')) c.text = value ?? '';
    }

    text('origin', _origin, trip?.origin);
    text('destination', _destination, trip?.destination);
    text('document_no', _document, trip?.documentNo);
    if (!_dirty.contains('waypoints')) {
      final value = _pending.containsKey('waypoints') ? (_pending['waypoints'] as List).cast<String>() : trip?.waypoints ?? const <String>[];
      while (_waypoints.length > value.length) {
        _waypoints.removeLast().dispose();
      }
      while (_waypoints.length < value.length) {
        _waypoints.add(TextEditingController());
      }
      for (var i = 0; i < value.length; i++) {
        if (_waypoints[i].text != value[i]) _waypoints[i].text = value[i];
      }
    }
    if (!_dirty.contains('project_id')) {
      if (_pending.containsKey('project_id')) {
        final snapshot = _queue.forTrip(_id).where((i) => i.kind == OutboxKind.update && i.data['project'] != null).lastOrNull?.data['project'];
        _project = snapshot == null || _pending['project_id'] == null ? null : Project.fromJson(snapshot as Json);
      } else {
        _project = trip?.project;
      }
    }
    for (final key in ['departure_odo_km', 'arrival_odo_km']) {
      if (_dirty.contains(key)) continue;
      final c = key == 'departure_odo_km' ? _departureOdo : _arrivalOdo;
      final value = _odo(key);
      if (c.text != (value?.toString() ?? '')) c.text = value?.toString() ?? '';
    }
    for (final key in ['fuel_cost', 'toll']) {
      if (_dirty.contains(key)) continue;
      final c = key == 'fuel_cost' ? _fuel : _toll;
      final value = _pendingExpense.containsKey(key) ? _pendingExpense[key] : trip?.expense?[key];
      if (c.text != (value?.toString() ?? '')) c.text = value?.toString() ?? '';
    }
    if (!_dirty.contains('account')) {
      _account = _pendingExpense.containsKey('account') ? _pendingExpense['account'] as String? : trip?.expense?['account'] as String?;
    }
    if (!_dirty.contains('sub_account')) {
      _subAccount = _pendingExpense.containsKey('sub_account') ? _pendingExpense['sub_account'] as String? : trip?.expense?['sub_account'] as String?;
    }
  }

  // ───────── 불러오기와 판독 조회 ─────────

  Future<void> _load({bool silent = false}) async {
    try {
      final trip = Trip.fromJson(await ref.read(apiProvider).get('/v1/trips/$_id') as Json);
      if (!mounted) return;
      setState(() {
        _trip = trip;
        _error = null;
        _loaded = true;
        for (final phase in [_departure, _arrival]) {
          if (_replacedPhotoId[phase] != null && trip.photo(phase)?.id != _replacedPhotoId[phase]) {
            _replacedPhotoId.remove(phase);
          }
        }
        _sync();
      });
      if (!trip.inProgress || trip.status == 'CANCELLED' || trip.confirmed) {
        unawaited(ref.read(movingTripsProvider.notifier).unmarkMoving(trip.id));
      }
      unawaited(_fillOrigin());
    } on ApiException catch (e) {
      if (!mounted) return;
      // 서버에 아직 닿지 못한 운행은 기기에 저장된 내용으로 보여 준다.
      setState(() {
        _loaded = true;
        if (!silent && !(e.status == 404 && _startItem != null)) _error = e;
        _sync();
      });
      unawaited(_fillOrigin());
    } on OfflineException catch (e) {
      if (!mounted) return;
      setState(() {
        _loaded = true;
        if (!silent) _error = e;
        _sync();
      });
      unawaited(_fillOrigin());
    }
    _schedulePoll();
  }

  /// 출발지 기본값은 직전 운행의 목적지다. 한 번만 채우고 입력으로 취급해 자동 저장한다.
  Future<void> _fillOrigin() async {
    if (_originDefaulted || _readOnly) return;
    if ((_trip?.origin ?? '').isNotEmpty || _pending.containsKey('origin') || _dirty.contains('origin')) {
      _originDefaulted = true;
      return;
    }
    _originDefaulted = true;
    final last = await ref.read(lastDestinationProvider(_id).future);
    if (!mounted || last == null || _origin.text.isNotEmpty || _dirty.contains('origin')) return;
    _origin.text = last;
    _changed('origin');
  }

  bool get _needsPoll {
    final trip = _trip;
    if (trip == null) return false;
    if (trip.routeCheck?.isPending ?? false) return true;
    for (final phase in [_departure, _arrival]) {
      final p = trip.photo(phase);
      if (p != null && (p.isReading || p.status == 'AWAITING_UPLOAD')) return true;
    }
    return trip.refuels.any((r) => r.isReading);
  }

  /// 처음 10초는 1초, 60초까지는 3초 간격. 그 뒤에는 멈추고 당겨서 새로 고친다.
  void _schedulePoll() {
    _poll?.cancel();
    if (!mounted || !_needsPoll) {
      if (_pollStopped && mounted) setState(() => _pollStopped = false);
      return;
    }
    if (_pollElapsed >= const Duration(seconds: 60)) {
      if (!_pollStopped && mounted) setState(() => _pollStopped = true);
      return;
    }
    final delay = _pollElapsed < const Duration(seconds: 10) ? const Duration(seconds: 1) : const Duration(seconds: 3);
    _poll = Timer(delay, () {
      _pollElapsed += delay;
      _load(silent: true);
    });
  }

  Future<void> _refresh() async {
    _pollElapsed = Duration.zero;
    setState(() => _pollStopped = false);
    _outbox.drain();
    await _load();
  }

  // ───────── 입력과 자동 저장 ─────────

  void _changed(String key) {
    _dirty.add(key);
    _save?.cancel();
    _save = Timer(const Duration(milliseconds: 800), () => unawaited(_flush()));
    if (mounted) setState(() {});
  }

  Object? _value(String key) => switch (key) {
    'origin' => _blankToNull(_origin.text),
    'destination' => _blankToNull(_destination.text),
    'document_no' => _blankToNull(_document.text),
    'waypoints' => [for (final c in _waypoints) if (c.text.trim().isNotEmpty) c.text.trim()],
    'project_id' => _project?.id,
    'departure_odo_km' => _intOrNull(_departureOdo.text, 1),
    'arrival_odo_km' => _intOrNull(_arrivalOdo.text, 1),
    'account' => _account,
    'sub_account' => _subAccount,
    'fuel_cost' => _intOrNull(_fuel.text, 0),
    'toll' => _intOrNull(_toll.text, 0),
    _ => null,
  };

  static String? _blankToNull(String text) => text.trim().isEmpty ? null : text.trim();
  static const _invalid = Object();

  /// 비어 있으면 null(비움), 숫자가 아니거나 최솟값보다 작으면 보내지 않는다.
  Object? _intOrNull(String text, int min) {
    if (text.trim().isEmpty) return null;
    final value = int.tryParse(text.trim());
    return value == null || value < min ? _invalid : value;
  }

  Future<void> _flush() async {
    _save?.cancel();
    final trip = _trip;
    final sent = <String, Object?>{};
    final fields = <String, dynamic>{};
    final expense = <String, dynamic>{};
    for (final key in _dirty.toList()) {
      final value = _value(key);
      if (identical(value, _invalid)) continue;
      sent[key] = value;
      final isExpense = key == 'fuel_cost' || key == 'toll' || key == 'account' || key == 'sub_account';
      (isExpense ? expense : fields)[key] = value;
    }
    final project = _project;
    final version = trip?.version;
    if (fields.isNotEmpty) {
      await _outbox.enqueueUpdate(_id, fields, serverVersion: version, project: !fields.containsKey('project_id') ? null : project?.toJson());
    }
    if (expense.isNotEmpty) await _outbox.enqueueExpense(_id, expense, serverVersion: version);
    if (!mounted) return;
    // 보내는 사이 사용자가 더 고친 칸은 계속 입력 중으로 둔다.
    setState(() {
      for (final e in sent.entries) {
        if (_listEquals(_value(e.key), e.value)) _dirty.remove(e.key);
      }
    });
  }

  static bool _listEquals(Object? a, Object? b) => a is List && b is List ? a.join('\u0000') == b.join('\u0000') : a == b;

  Future<void> _pickProject() async {
    final result = await showModalBottomSheet<_ProjectChoice>(
      context: context, isScrollControlled: true, builder: (_) => _ProjectSheet(selected: _project));
    if (result == null || !mounted) return;
    setState(() {
      _project = result.project;
    });
    _changed('project_id');
  }

  Future<void> _editTime(String key) async {
    final current = _time(key) ?? DateTime.now();
    final date = await showDatePicker(
      context: context, initialDate: current, firstDate: DateTime(2020), lastDate: DateTime.now().add(const Duration(days: 1)));
    if (date == null || !mounted) return;
    final time = await showTimePicker(context: context, initialTime: TimeOfDay.fromDateTime(current));
    if (time == null) return;
    final next = DateTime(date.year, date.month, date.day, time.hour, time.minute);
    await _outbox.enqueueUpdate(_id, {key: toIso(next)}, serverVersion: _version);
    if (mounted) setState(_sync);
  }

  // ───────── 사진 ─────────

  Future<void> _photo(String phase, PhotoSource source) async {
    try {
      final oldPhotoId = _trip?.photo(phase)?.id;
      final done = await TripCapture(ref).photo(
        tripId: _id, phase: phase, source: source, serverVersion: _version, serverHasPhoto: oldPhotoId != null);
      if (done && mounted) {
        _pollElapsed = Duration.zero;
        setState(() {
          _pollStopped = false;
          if (oldPhotoId != null) _replacedPhotoId[phase] = oldPhotoId;
        });
        _schedulePoll();
      }
    } on PhotoRejected catch (e) {
      _notify('$e');
    } on PlatformException {
      _notify('사진을 가져오지 못했습니다. 카메라와 사진 권한을 확인하세요');
    }
  }

  Future<void> _receipt(PhotoSource source) async {
    try {
      await TripCapture(ref).receipt(tripId: _id, source: source, serverVersion: _version);
      _pollElapsed = Duration.zero;
      _schedulePoll();
    } on PhotoRejected catch (e) {
      _notify('$e');
    } on PlatformException {
      _notify('사진을 가져오지 못했습니다. 카메라와 사진 권한을 확인하세요');
    }
  }

  /// 사용자가 확인한 주유 값을 저장한다. 앞선 전송이 끝난 최신 version이 필요하다.
  Future<String?> _saveRefuel(Refuel refuel, double liters, int amount, String card) async {
    try {
      await _outbox.drain();
      if (_queue.forTrip(_id).any((i) => i.status == OutboxStatus.queued)) return '전송 대기 중입니다. 연결된 뒤 다시 저장하세요';
      final latest = Trip.fromJson(await ref.read(apiProvider).get('/v1/trips/$_id') as Json);
      await ref.read(apiProvider).patch('/v1/refuels/${refuel.id}', {
        'version': latest.version, 'liters': liters, 'amount': amount, 'card_type': card});
      await _load(silent: true);
      return null;
    } on ApiException catch (e) {
      return e.toString();
    } on OfflineException catch (e) {
      return e.toString();
    }
  }

  void _notify(String message) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));

  void _close() => context.canPop() ? context.pop() : context.go('/trip');

  Future<void> _startMoving() async {
    await _flush();
    await ref.read(movingTripsProvider.notifier).markMoving(_id);
  }

  Future<void> _backToRoute() async {
    await ref.read(movingTripsProvider.notifier).unmarkMoving(_id);
  }

  /// 입력한 값을 바로 보내고 같은 화면에서 거리와 경고를 새로 받는다. 화면은 닫지 않는다.
  Future<void> _saveNow() async {
    await _flush();
    await _outbox.drain();
    _pollElapsed = Duration.zero;
    await _load(silent: true);
  }

  /// 도착까지 입력한 뒤에도 운행 정보 화면에 머문다. 저장 결과(거리·경고)를 같은 화면에서 보여 준다.
  Future<void> _finishAndStay() async {
    await _saveNow();
    if (mounted) _notify('저장했습니다');
  }

  String? _routeBlockReason(OutboxData queue) {
    final depKm = _odo('departure_odo_km');
    if (depKm == null || depKm < 1) {
      final photo = _trip?.photo(_departure);
      final local = queue.photoItem(_id, _departure);
      final needsManual = local == null && photo != null && !photo.isReading && photo.status != 'AWAITING_UPLOAD';
      return needsManual ? '출발 ODO를 입력하세요' : '출발 사진을 읽는 중입니다';
    }
    if (_origin.text.trim().isEmpty || _destination.text.trim().isEmpty) {
      return '출발지와 목적지를 입력하세요';
    }
    return null;
  }

  String? _arrivalBlockReason(OutboxData queue) {
    final arrKm = _odo('arrival_odo_km');
    if (arrKm == null || arrKm < 1) {
      final photo = _trip?.photo(_arrival);
      final local = queue.photoItem(_id, _arrival);
      final needsManual = local == null && photo != null && !photo.isReading && photo.status != 'AWAITING_UPLOAD';
      return needsManual ? '도착 ODO를 입력하세요' : '도착 사진을 읽는 중입니다';
    }
    return null;
  }

  String _routeSummary() {
    final stops = [
      if (_origin.text.trim().isNotEmpty) _origin.text.trim(),
      for (final c in _waypoints) if (c.text.trim().isNotEmpty) c.text.trim(),
      if (_destination.text.trim().isNotEmpty) _destination.text.trim(),
    ];
    return stops.isEmpty ? '-' : stops.join(' → ');
  }

  // ───────── 화면 ─────────

  @override
  Widget build(BuildContext context) {
    ref.listen(outboxProvider, (before, next) {
      final was = before?.forTrip(_id).length ?? 0;
      if (next.forTrip(_id).length < was) {
        _pollElapsed = Duration.zero;
        _load(silent: true);
      } else if (mounted) {
        setState(_sync);
      }
    });
    final queue = ref.watch(outboxProvider);
    final movingIds = ref.watch(movingTripsProvider);
    final hasLocal = _startItem != null;
    final Widget body;
    if (!_loaded && !hasLocal) {
      body = const Center(child: CircularProgressIndicator());
    } else if (_trip == null && !hasLocal) {
      body = PageBody(onRefresh: _refresh, children: [
        ErrorNote(_error ?? '운행을 찾을 수 없습니다', onRetry: _load),
      ]);
    } else {
      body = _content(queue, movingIds.contains(_id));
    }
    return Scaffold(appBar: AppBar(title: const Text('운행 정보')), body: body);
  }

  Widget _content(OutboxData queue, bool isMoving) {
    final problems = queue.problems(_id);
    final waiting = queue.forTrip(_id).where((i) => i.status == OutboxStatus.queued).toList();
    final connectionNote = waiting.map((i) => i.error).whereType<String>().firstOrNull;
    final banners = <Widget>[
      if (_error != null) ...[ErrorNote(_error!, onRetry: _load), const SizedBox(height: 12)],
      for (final p in problems) ...[OutboxProblemTile(p), const SizedBox(height: 12)],
      if (waiting.isNotEmpty) ...[
        Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          StatusBadge(waiting.any((i) => i.photo != null) ? '사진 전송 대기' : '저장 대기', tone: Tone.warning),
          if (connectionNote != null) Text(connectionNote, style: AppText.control),
        ]),
        const SizedBox(height: 12),
      ],
    ];

    if (_readOnly) {
      return PageBody(
        onRefresh: _refresh,
        bottom: FilledButton(onPressed: _close, child: const Text('완료')),
        children: [
          const Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            StatusBadge('확인된 기록', tone: Tone.success), Text('관리자만 고칠 수 있습니다', style: AppText.control)]),
          const SizedBox(height: 12),
          ...banners,
          _photoPanel(_departure, '출발 사진', queue),
          const SizedBox(height: sectionGap),
          _form(),
          if (_arrivalRegistered) ...[
            const SizedBox(height: sectionGap),
            _photoPanel(_arrival, '도착 사진', queue),
            const SizedBox(height: sectionGap),
            _summary(),
            const SizedBox(height: sectionGap),
            if (_personal) _expensePanel() else _refuelPanel(queue),
          ],
          const SizedBox(height: 8),
        ]);
    }

    final stage = _arrivalRegistered
        ? _TripStage.arrival
        : (isMoving ? _TripStage.moving : _TripStage.route);

    return switch (stage) {
      _TripStage.route => _routeBody(queue, banners),
      _TripStage.moving => _movingBody(banners),
      _TripStage.arrival => _arrivalBody(queue, banners),
    };
  }

  Widget _routeBody(OutboxData queue, List<Widget> banners) {
    final reason = _routeBlockReason(queue);
    return PageBody(
      onRefresh: _refresh,
      bottom: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (reason != null) ...[
            Text(reason, style: AppText.control, textAlign: TextAlign.center),
            const SizedBox(height: 8),
          ],
          FilledButton(
            onPressed: reason == null ? _startMoving : null,
            child: const Text('이동 시작'),
          ),
        ],
      ),
      children: [
        _StepBar(currentIndex: _TripStage.route.stepIndex),
        const SizedBox(height: 16),
        ...banners,
        _photoPanel(_departure, '출발 사진', queue),
        if (_pollStopped) const Padding(
          padding: EdgeInsets.only(top: 12), child: Text('판독이 길어지고 있습니다. 아래로 당겨 새로 고치세요', style: AppText.control)),
        const SizedBox(height: sectionGap),
        _form(),
        const SizedBox(height: 8),
      ],
    );
  }

  Widget _movingBody(List<Widget> banners) {
    return PageBody(
      onRefresh: _refresh,
      bottom: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          FilledButton.icon(
            onPressed: () => _photo(_arrival, PhotoSource.camera),
            icon: const Icon(Icons.photo_camera_outlined, size: 24),
            label: const Text('도착 사진 찍기'),
          ),
          const SizedBox(height: 12),
          SecondaryButton(
            label: '사진 선택',
            icon: Icons.photo_library_outlined,
            onPressed: () => _photo(_arrival, PhotoSource.gallery),
          ),
        ],
      ),
      children: [
        _StepBar(currentIndex: _TripStage.moving.stepIndex),
        const SizedBox(height: 16),
        ...banners,
        _movingSummary(),
        if (_pollStopped) const Padding(
          padding: EdgeInsets.only(top: 12), child: Text('판독이 길어지고 있습니다. 아래로 당겨 새로 고치세요', style: AppText.control)),
        const SizedBox(height: 12),
        SecondaryButton(label: '출발 정보 수정', onPressed: _backToRoute),
        const SizedBox(height: 8),
      ],
    );
  }

  Widget _arrivalBody(OutboxData queue, List<Widget> banners) {
    final reason = _arrivalBlockReason(queue);
    return PageBody(
      onRefresh: _refresh,
      bottom: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (reason != null) ...[
            Text(reason, style: AppText.control, textAlign: TextAlign.center),
            const SizedBox(height: 8),
          ],
          FilledButton(
            onPressed: reason == null ? _finishAndStay : null,
            child: const Text('완료'),
          ),
        ],
      ),
      children: [
        _StepBar(currentIndex: _TripStage.arrival.stepIndex),
        const SizedBox(height: 16),
        ...banners,
        _photoPanel(_arrival, '도착 사진', queue),
        if (_pollStopped) const Padding(
          padding: EdgeInsets.only(top: 12), child: Text('판독이 길어지고 있습니다. 아래로 당겨 새로 고치세요', style: AppText.control)),
        const SizedBox(height: sectionGap),
        _summary(),
        const SizedBox(height: sectionGap),
        _form(),
        const SizedBox(height: sectionGap),
        if (_personal) _expensePanel() else _refuelPanel(queue),
        const SizedBox(height: 8),
      ],
    );
  }

  Widget _movingSummary() {
    final vehicle = _vehicle;
    Widget row(String label, String value) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(child: Text(label, style: AppText.label)),
        const SizedBox(width: 12),
        Flexible(flex: 2, child: Text(value, textAlign: TextAlign.end, style: AppText.body)),
      ]),
    );
    return Panel(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('운행 요약', style: AppText.section),
          StatusBadge('이동 중', tone: Tone.info),
        ]),
        const SizedBox(height: 12),
        if (vehicle != null) row('차량', '${vehicle.plateNo} · ${vehicle.model}'),
        row('경로', _routeSummary()),
        row('출발 ODO', formatKm(_odo('departure_odo_km'))),
        row('출발 일시', formatDateTime(_time('started_at'))),
        if (_trip?.routeCheck != null) _routeCheckRow(_trip!.routeCheck!),
      ]),
    );
  }

  Widget _field(String label, TextEditingController controller, String key, {TextInputType? type, String? suffix, bool digits = false}) =>
      Labeled(label: label, child: TextField(
        controller: controller, enabled: !_readOnly, keyboardType: type, textInputAction: TextInputAction.next,
        inputFormatters: digits ? [FilteringTextInputFormatter.digitsOnly] : null,
        decoration: InputDecoration(suffixText: suffix), onChanged: (_) => _changed(key)));

  Widget _form() {
    final projectLabel = _project == null ? '' : '${_project!.code} ${_project!.name}';
    return Panel(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
    const Text('운행 정보', style: AppText.section),
    const SizedBox(height: 16),
    _field('출발지', _origin, 'origin'),
    for (var i = 0; i < _waypoints.length; i++) ...[
      const SizedBox(height: 16),
      Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
        Expanded(child: Labeled(label: '경유지 ${i + 1}', child: TextField(
          controller: _waypoints[i], enabled: !_readOnly, textInputAction: TextInputAction.next, onChanged: (_) => _changed('waypoints')))),
        if (!_readOnly) IconButton(
          tooltip: '경유지 삭제', constraints: const BoxConstraints(minWidth: 52, minHeight: 52),
          onPressed: () => setState(() {
            _waypoints.removeAt(i).dispose();
            _changed('waypoints');
          }),
          icon: const Icon(Icons.close)),
      ]),
    ],
    if (!_readOnly) Align(alignment: Alignment.centerLeft, child: TextButton.icon(
      onPressed: () => setState(() => _waypoints.add(TextEditingController())), icon: const Icon(Icons.add, size: 20), label: const Text('경유지 추가'))),
    const SizedBox(height: 16),
    _field('목적지', _destination, 'destination'),
    const SizedBox(height: 16),
    Labeled(
      label: '프로젝트',
      child: InkWell(
        onTap: _readOnly ? null : _pickProject,
        borderRadius: BorderRadius.circular(12),
        child: InputDecorator(
          isEmpty: projectLabel.isEmpty,
          decoration: InputDecoration(
            enabled: !_readOnly,
            hintText: '선택',
            suffixIcon: const Icon(Icons.expand_more),
          ),
          child: Text(
            projectLabel,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: Theme.of(context).textTheme.bodyLarge?.copyWith(
              color: _readOnly ? AppColors.muted : AppColors.body,
            ),
          ),
        ),
      ),
    ),
    if (_personal) ...[const SizedBox(height: 16), _field('업무 문서번호', _document, 'document_no')],
  ]));
  }

  // ───────── 사진과 판독 상태 ─────────

  Widget _photoPanel(String phase, String title, OutboxData queue) {
    final departure = phase == _departure;
    final key = departure ? 'departure_odo_km' : 'arrival_odo_km';
    final controller = departure ? _departureOdo : _arrivalOdo;
    final serverPhoto = _trip?.photo(phase);
    final photo = (serverPhoto != null && serverPhoto.id == _replacedPhotoId[phase]) ? null : serverPhoto;
    final local = queue.photoItem(_id, phase);
    final km = _odo(key);
    final editing = departure ? _editDeparture : _editArrival;
    final needsCheck = km == null && local == null && photo?.status == 'NEEDS_CHECK';
    final suggested = photo?.suggestedKm;
    void setEditing(bool v) => setState(() => departure ? _editDeparture = v : _editArrival = v);
    final invalid = identical(_intOrNull(controller.text, 1), _invalid);

    return Panel(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(title, style: AppText.section),
      const SizedBox(height: 12),
      _PhotoView(
        photoId: photo?.id,
        path: local?.photo?.path,
        url: photo?.url,
        cropUrl: photo?.cropUrl,
        isReading: photo != null && (photo.isReading || photo.status == 'AWAITING_UPLOAD'),
      ),
      if (_personal && photo?.uploadedAt != null) ...[
        const SizedBox(height: 8),
        Text('촬영 ${photo!.capturedAt == null ? '미확인' : formatDateTime(photo.capturedAt!.toLocal())} · '
            '업로드 ${formatDateTime(photo.uploadedAt!.toLocal())}', style: AppText.control),
      ],
      const SizedBox(height: 16),
      if (km != null)
        Wrap(spacing: 12, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text(formatKm(km), style: AppText.metric),
          if (photo?.aiValueKm != null) StatusBadge(photo!.aiValueKm == km ? '자동 판독' : '직접 입력', tone: photo.aiValueKm == km ? Tone.info : Tone.neutral),
          if (local != null) const StatusBadge('사진 전송 대기', tone: Tone.warning),
          if (!_readOnly) TextButton(onPressed: () => setEditing(!editing), child: Text(editing ? '닫기' : '수정')),
        ])
      else if (needsCheck)
        Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const StatusBadge('확인 필요', tone: Tone.warning),
          if (suggested != null) ...[
            const SizedBox(height: 8),
            Text('읽은 값 ${formatKm(suggested)}', style: AppText.body),
            if (!_readOnly) TextButton(onPressed: () {
              (departure ? _departureOdo : _arrivalOdo).text = '$suggested';
              setEditing(true);
              _changed(key);
            }, child: const Text('이 값으로 입력')),
          ],
        ])
      else
        Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          const Row(mainAxisSize: MainAxisSize.min, children: [
            SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2)),
            SizedBox(width: 12),
            Text('읽는 중', style: AppText.subtitle),
          ]),
          if (local != null) const StatusBadge('사진 전송 대기', tone: Tone.warning),
          if (!_readOnly && !editing) TextButton(onPressed: () => setEditing(true), child: const Text('직접 입력')),
        ]),
      if (editing && !_readOnly) ...[
        const SizedBox(height: 16),
        Labeled(label: '${departure ? '출발' : '도착'} ODO', child: TextField(
          controller: controller, keyboardType: TextInputType.number, inputFormatters: [FilteringTextInputFormatter.digitsOnly],
          decoration: InputDecoration(suffixText: 'km', errorText: invalid ? '1 이상의 숫자를 입력하세요' : null), onChanged: (_) => _changed(key))),
        const SizedBox(height: 12),
        SecondaryButton(label: '저장', onPressed: invalid || controller.text.trim().isEmpty ? null : _saveNow),
      ],
      if (!_readOnly) ...[
        const SizedBox(height: 16),
        if (needsCheck) ...[
          if (!editing) SecondaryButton(label: '직접 입력', onPressed: () => setEditing(true)),
          if (!editing) const SizedBox(height: 8),
          SecondaryButton(label: '다시 찍기', icon: Icons.photo_camera_outlined, onPressed: () => _photo(phase, PhotoSource.camera)),
          const SizedBox(height: 8),
          SecondaryButton(label: '사진 선택', icon: Icons.photo_library_outlined, onPressed: () => _photo(phase, PhotoSource.gallery)),
        ] else
          Wrap(spacing: 8, children: [
            TextButton(onPressed: () => _photo(phase, PhotoSource.camera), child: const Text('다시 찍기')),
            TextButton(onPressed: () => _photo(phase, PhotoSource.gallery), child: const Text('사진 선택')),
          ]),
      ],
    ]));
  }

  // ───────── 도착 후 ─────────

  Widget _summary() {
    final trip = _trip;
    Widget row(String label, String value, {VoidCallback? onEdit}) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(children: [
        Expanded(child: Text(label, style: AppText.label)),
        Flexible(child: Text(value, textAlign: TextAlign.end, style: AppText.body)),
        if (onEdit != null && !_readOnly) TextButton(onPressed: onEdit, child: const Text('수정')),
      ]));
    return Panel(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Text('운행 요약', style: AppText.section),
      const SizedBox(height: 8),
      row('출발 ODO', formatKm(_odo('departure_odo_km'))),
      row('도착 ODO', formatKm(_odo('arrival_odo_km'))),
      row('거리', formatKm(trip?.distanceKm)),
      if (trip?.routeCheck != null) _routeCheckRow(trip!.routeCheck!),
      row('출발 일시', formatDateTime(_time('started_at')), onEdit: () => _editTime('started_at')),
      row('도착 일시', formatDateTime(_time('ended_at')), onEdit: () => _editTime('ended_at')),
      if (trip != null && trip.issues.isNotEmpty) ...[
        const SizedBox(height: 12),
        for (final issue in trip.issues) Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(color: _tone(issue).background, borderRadius: BorderRadius.circular(12)),
            child: Text(issue.message, style: AppText.control.copyWith(color: _tone(issue).foreground)))),
      ],
    ]));
  }

  Widget _routeCheckRow(RouteCheck routeCheck) {
    final text = switch (routeCheck.status) {
      'PENDING' => '지도 거리 확인 중',
      'OK' => '지도 거리(편도) ${formatRouteKm(routeCheck.routeKm)}',
      'FAILED' => routeCheck.message ?? '지도 거리를 확인하지 못했습니다',
      _ => routeCheck.message ?? '지도 거리를 확인하지 못했습니다',
    };
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Text(
        text,
        style: AppText.control.copyWith(color: routeCheck.isFailed ? AppColors.warningFg : AppColors.muted),
      ),
    );
  }

  Tone _tone(Issue issue) => switch (issue.severity) { 'ERROR' => Tone.danger, 'WARNING' => Tone.warning, _ => Tone.info };

  void _selectAccount(String? value) {
    _account = value;
    _subAccount = null;
    _dirty
      ..add('account')
      ..add('sub_account');
    _save?.cancel();
    _save = Timer(const Duration(milliseconds: 800), () => unawaited(_flush()));
    if (mounted) setState(() {});
  }

  Widget _expensePanel() {
    final categoriesAsync = ref.watch(expenseCategoriesProvider);
    return Panel(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const Text('경비', style: AppText.section),
      const SizedBox(height: 16),
      categoriesAsync.when(
        loading: () => const Labeled(
          label: '비용 계정',
          child: Padding(
            padding: EdgeInsets.symmetric(vertical: 12),
            child: Row(children: [
              SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
              SizedBox(width: 8),
              Text('불러오는 중', style: AppText.control),
            ]),
          ),
        ),
        error: (_, _) => Labeled(
          label: '비용 계정',
          child: Row(children: [
            Expanded(
              child: Text(
                _account ?? '목록을 불러오지 못했습니다',
                style: AppText.control,
              ),
            ),
            TextButton(onPressed: () => ref.invalidate(expenseCategoriesProvider), child: const Text('다시 시도')),
          ]),
        ),
        data: (categories) {
          final accountNames = [
            for (final c in categories) c.account,
            if (_account != null && !categories.any((c) => c.account == _account)) _account!,
          ];
          final selectedCategory = categories.where((c) => c.account == _account).firstOrNull;
          final subAccounts = [
            if (selectedCategory != null) ...selectedCategory.subAccounts,
            if (selectedCategory != null &&
                selectedCategory.subAccounts.isNotEmpty &&
                _subAccount != null &&
                !selectedCategory.subAccounts.contains(_subAccount))
              _subAccount!,
          ];
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Labeled(
              label: '비용 계정',
              child: DropdownButtonFormField<String?>(
                key: ValueKey('expense-account-${_account ?? ''}'),
                initialValue: _account,
                isExpanded: true,
                decoration: const InputDecoration(hintText: '선택'),
                items: [
                  const DropdownMenuItem<String?>(value: null, child: Text('선택 안 함')),
                  for (final name in accountNames) DropdownMenuItem<String?>(value: name, child: Text(name)),
                ],
                onChanged: _readOnly ? null : _selectAccount,
              ),
            ),
            if (subAccounts.isNotEmpty) ...[
              const SizedBox(height: 16),
              Labeled(
                label: '세부계정',
                child: DropdownButtonFormField<String?>(
                  key: ValueKey('expense-sub-${_account ?? ''}-${_subAccount ?? ''}'),
                  initialValue: _subAccount,
                  isExpanded: true,
                  decoration: const InputDecoration(hintText: '선택'),
                  items: [
                    const DropdownMenuItem<String?>(value: null, child: Text('선택 안 함')),
                    for (final sub in subAccounts) DropdownMenuItem<String?>(value: sub, child: Text(sub)),
                  ],
                  onChanged: _readOnly ? null : (v) {
                    _subAccount = v;
                    _changed('sub_account');
                  },
                ),
              ),
            ],
          ]);
        },
      ),
      const SizedBox(height: 16),
      _field('유류비', _fuel, 'fuel_cost', type: TextInputType.number, suffix: '원', digits: true),
      const SizedBox(height: 16),
      _field('통행료', _toll, 'toll', type: TextInputType.number, suffix: '원', digits: true),
    ]));
  }

  Widget _refuelPanel(OutboxData queue) {
    final refuels = _trip?.refuels ?? const <Refuel>[];
    final known = {for (final r in refuels) r.id};
    // 서버에 아직 닿지 못한 영수증은 자리만 만들어 둔다.
    final waiting = [for (final i in queue.forTrip(_id)) if (i.kind == OutboxKind.refuel && !known.contains(i.photo!.id)) i];
    return Panel(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Text('주유', style: AppText.section),
      const SizedBox(height: 16),
      if (refuels.isEmpty && waiting.isEmpty) const EmptyState('주유 기록이 없습니다'),
      for (final item in waiting) ...[
        RefuelTile(
          key: ValueKey(item.photo!.id), waitingUpload: true, readOnly: true, onSave: (_, _, _) async => null,
          refuel: Refuel.fromJson({'id': item.photo!.id, 'analysis_status': 'AWAITING_UPLOAD'})),
        const SizedBox(height: 12),
      ],
      for (final r in refuels) ...[
        RefuelTile(
          key: ValueKey('${r.id}-${r.liters}-${r.amount}-${r.cardType}-${r.status}'), refuel: r, waitingUpload: queue.items.any((i) => i.photo?.id == r.id),
          readOnly: _readOnly, onSave: (l, a, c) => _saveRefuel(r, l, a, c)),
        const SizedBox(height: 12),
      ],
      if (!_readOnly) ...[
        SecondaryButton(label: '영수증 찍기', icon: Icons.receipt_long_outlined, onPressed: () => _receipt(PhotoSource.camera)),
        const SizedBox(height: 8),
        SecondaryButton(label: '영수증 사진 선택', icon: Icons.photo_library_outlined, onPressed: () => _receipt(PhotoSource.gallery)),
      ],
    ]));
  }
}

class _StepBar extends StatelessWidget {
  const _StepBar({required this.currentIndex});
  final int currentIndex;

  static const _labels = ['출발 사진', '경로', '이동', '도착'];

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: 6,
      runSpacing: 6,
      children: [
        for (var i = 0; i < _labels.length; i++)
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
            decoration: ShapeDecoration(
              color: i == currentIndex
                  ? AppColors.brand
                  : (i < currentIndex ? AppColors.blue100 : AppColors.soft),
              shape: StadiumBorder(
                side: i > currentIndex ? const BorderSide(color: AppColors.blue200) : BorderSide.none,
              ),
            ),
            child: Text(
              _labels[i],
              style: AppText.control.copyWith(
                color: i == currentIndex
                    ? Colors.white
                    : (i < currentIndex ? AppColors.brand : AppColors.muted),
                fontWeight: i == currentIndex ? FontWeight.w600 : FontWeight.w500,
              ),
            ),
          ),
      ],
    );
  }
}

class _PhotoView extends StatefulWidget {
  const _PhotoView({this.photoId, this.path, this.url, this.cropUrl, this.isReading = false});
  final String? photoId, path, url, cropUrl;
  final bool isReading;

  @override
  State<_PhotoView> createState() => _PhotoViewState();
}

class _PhotoViewState extends State<_PhotoView> {
  bool _cropFailed = false;

  @override
  void didUpdateWidget(covariant _PhotoView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.photoId != widget.photoId ||
        oldWidget.cropUrl != widget.cropUrl ||
        oldWidget.path != widget.path) {
      _cropFailed = false;
    }
  }

  Widget _placeholder() => const Center(child: Icon(Icons.image_outlined, size: 40, color: AppColors.muted));

  Widget _fullImage() {
    if (widget.path != null) {
      return Image.file(File(widget.path!), fit: BoxFit.cover, errorBuilder: (_, _, _) => _placeholder());
    }
    if (widget.url != null && widget.url!.isNotEmpty) {
      return Image.network(widget.url!, fit: BoxFit.cover, errorBuilder: (_, _, _) => _placeholder());
    }
    return _placeholder();
  }

  void _openFullPhoto(BuildContext context, String url) {
    Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        fullscreenDialog: true,
        builder: (_) => _FullPhotoViewer(url: url),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final hasCrop = widget.path == null &&
        !widget.isReading &&
        widget.cropUrl != null &&
        widget.cropUrl!.isNotEmpty &&
        !_cropFailed;

    if (hasCrop) {
      final hasOriginal = widget.url != null && widget.url!.isNotEmpty;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: 8,
            runSpacing: 4,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              const Text('판독한 부분', style: AppText.control),
              if (hasOriginal)
                TextButton(
                  style: TextButton.styleFrom(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                    minimumSize: const Size(0, 36),
                    tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                    textStyle: AppText.control.copyWith(fontWeight: FontWeight.w600),
                  ),
                  onPressed: () => _openFullPhoto(context, widget.url!),
                  child: const Text('전체 사진 보기'),
                ),
            ],
          ),
          const SizedBox(height: 8),
          ClipRRect(
            borderRadius: BorderRadius.circular(12),
            child: Container(
              height: 108,
              width: double.infinity,
              decoration: BoxDecoration(
                color: AppColors.soft,
                border: Border.all(color: AppColors.blue200),
                borderRadius: BorderRadius.circular(12),
              ),
              child: Image.network(
                widget.cropUrl!,
                key: ValueKey('crop-${widget.cropUrl}'),
                fit: BoxFit.contain,
                errorBuilder: (_, _, _) {
                  // 잘린 사진을 불러오지 못하면 전체 사진으로 되돌린다.
                  WidgetsBinding.instance.addPostFrameCallback((_) {
                    if (mounted && !_cropFailed) setState(() => _cropFailed = true);
                  });
                  return _fullImage();
                },
              ),
            ),
          ),
        ],
      );
    }

    return ClipRRect(
      borderRadius: BorderRadius.circular(12),
      child: Container(
        height: 200,
        width: double.infinity,
        decoration: BoxDecoration(
          color: AppColors.soft,
          border: Border.all(color: AppColors.blue200),
          borderRadius: BorderRadius.circular(12),
        ),
        child: _fullImage(),
      ),
    );
  }
}

class _FullPhotoViewer extends StatelessWidget {
  const _FullPhotoViewer({required this.url});
  final String url;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        automaticallyImplyLeading: false,
        title: const Text('전체 사진'),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('닫기'),
          ),
        ],
      ),
      body: SafeArea(
        child: SizedBox.expand(
          child: InteractiveViewer(
            minScale: 1,
            maxScale: 5,
            child: Center(
              child: Image.network(
                url,
                fit: BoxFit.contain,
                errorBuilder: (_, _, _) => const Center(
                  child: Text('사진을 불러오지 못했습니다', style: AppText.control),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _ProjectChoice {
  const _ProjectChoice(this.project);
  final Project? project;
}

class _ProjectSheet extends ConsumerStatefulWidget {
  const _ProjectSheet({this.selected});
  final Project? selected;

  @override
  ConsumerState<_ProjectSheet> createState() => _ProjectSheetState();
}

class _ProjectSheetState extends ConsumerState<_ProjectSheet> {
  final _controller = TextEditingController();
  Timer? _debounce;
  String _input = '';
  String _query = '';

  @override
  void dispose() {
    _debounce?.cancel();
    _controller.dispose();
    super.dispose();
  }

  void _onChanged(String value) {
    final trimmed = value.trim();
    _debounce?.cancel();
    setState(() => _input = trimmed);
    if (trimmed.length < 2) {
      if (_query.isNotEmpty) setState(() => _query = '');
      return;
    }
    _debounce = Timer(const Duration(milliseconds: 300), () {
      if (mounted) setState(() => _query = trimmed);
    });
  }

  Widget _tile(Project p, {required bool isSelected}) => ListTile(
        selected: isSelected,
        selectedTileColor: AppColors.blue100,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        title: Text('${p.code} ${p.name}', maxLines: 2, overflow: TextOverflow.ellipsis),
        trailing: p.completed ? const StatusBadge('완료', tone: Tone.success) : null,
        onTap: () => Navigator.of(context).pop(_ProjectChoice(p)),
      );

  @override
  Widget build(BuildContext context) {
    final projects = ref.watch(projectsProvider(_query));
    final selected = widget.selected;
    return Padding(
      padding: EdgeInsets.fromLTRB(pagePadding, 20, pagePadding, MediaQuery.of(context).viewInsets.bottom + 20),
      child: SizedBox(height: MediaQuery.of(context).size.height * 0.6, child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Text('프로젝트', style: AppText.section),
        const SizedBox(height: 12),
        TextField(
          controller: _controller,
          decoration: InputDecoration(
            hintText: '예: 시스템',
            prefixIcon: const Icon(Icons.search, color: AppColors.muted),
            suffixIcon: _input.isEmpty
                ? null
                : IconButton(
                    tooltip: '검색어 지우기',
                    icon: const Icon(Icons.close, color: AppColors.muted),
                    onPressed: () {
                      _controller.clear();
                      _onChanged('');
                    },
                  ),
          ),
          onChanged: _onChanged,
        ),
        if (_input.length < 2) ...[
          const SizedBox(height: 8),
          const Text('번호나 이름을 2자 이상 입력하세요', style: AppText.control),
        ],
        const SizedBox(height: 12),
        Expanded(child: projects.when(
          loading: () => const Center(child: CircularProgressIndicator()),
          error: (e, _) => ErrorNote(e, onRetry: () => ref.invalidate(projectsProvider(_query))),
          data: (rows) {
            final keepSelected = selected != null && !rows.any((p) => p.id == selected.id);
            return ListView(children: [
              ListTile(title: const Text('프로젝트 없음'), onTap: () => Navigator.of(context).pop(const _ProjectChoice(null))),
              if (keepSelected) ...[
                const Padding(
                  padding: EdgeInsets.fromLTRB(16, 8, 16, 4),
                  child: Text('현재 선택', style: AppText.control),
                ),
                _tile(selected, isSelected: true),
              ],
              if (_query.isEmpty && rows.isNotEmpty)
                const Padding(
                  padding: EdgeInsets.fromLTRB(16, 8, 16, 4),
                  child: Text('최근 사용', style: AppText.control),
                ),
              if (rows.isEmpty) const EmptyState('찾는 프로젝트가 없습니다'),
              for (final p in rows) _tile(p, isSelected: selected?.id == p.id),
            ]);
          })),
      ])));
  }
}
