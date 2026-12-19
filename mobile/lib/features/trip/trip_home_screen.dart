import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api.dart';
import '../../core/format.dart';
import '../../core/models.dart';
import '../../core/selected_vehicle.dart';
import '../../core/theme.dart';
import '../../core/widgets.dart';
import 'outbox.dart';
import 'outbox_widgets.dart';
import 'trip_support.dart';

/// 홈에 보이는 운행 한 건. 서버에 아직 닿지 않은 운행은 기기에 저장된 내용으로 만든다.
class _TripCard {
  const _TripCard({
    required this.id, required this.vehicle, required this.startedAt, required this.inProgress,
    required this.pendingPhoto, required this.arrivalQueued, required this.missing, this.version,
  });
  final String id;
  final Vehicle vehicle;
  final DateTime startedAt;
  final bool inProgress, pendingPhoto, arrivalQueued, missing;
  final int? version;
}

List<_TripCard> _cards(List<Trip> trips, OutboxData outbox) {
  final onServer = {for (final t in trips) t.id};
  return [
    for (final item in outbox.items)
      if (item.kind == OutboxKind.start && !onServer.contains(item.tripId))
        _TripCard(
          id: item.tripId, vehicle: Vehicle.fromJson(item.data['vehicle'] as Json), startedAt: DateTime.parse(item.data['started_at'] as String).toLocal(),
          inProgress: true, pendingPhoto: true, arrivalQueued: outbox.photoItem(item.tripId, 'ARRIVAL') != null, missing: true),
    for (final t in trips)
      if (t.status != 'CANCELLED' && !t.confirmed && (t.inProgress || t.missingFields.isNotEmpty || t.pendingUploadPhases.isNotEmpty))
        _TripCard(
          id: t.id, vehicle: t.vehicle, startedAt: t.startedAt, inProgress: t.inProgress, version: t.version,
          pendingPhoto: t.pendingUploadPhases.isNotEmpty || outbox.hasPhotoFor(t.id),
          arrivalQueued: outbox.photoItem(t.id, 'ARRIVAL') != null, missing: t.missingFields.isNotEmpty),
  ];
}

class TripHomeScreen extends ConsumerStatefulWidget {
  const TripHomeScreen({super.key});

  @override
  ConsumerState<TripHomeScreen> createState() => _TripHomeScreenState();
}

class _TripHomeScreenState extends ConsumerState<TripHomeScreen> with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) => _resume(recover: true));
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _resume();
  }

  /// 앱을 다시 열거나 화면에 돌아왔을 때 밀린 전송을 이어 보낸다.
  Future<void> _resume({bool recover = false}) async {
    if (!mounted) return;
    final outbox = ref.read(outboxProvider.notifier);
    outbox.drain();
    ref.invalidate(tripListProvider);
    if (!recover) return;
    try {
      final tripId = await TripCapture(ref).recoverLost();
      if (tripId != null && mounted) unawaited(_open(tripId));
    } catch (_) {
      // 되살릴 사진이 없거나 읽을 수 없으면 새로 찍으면 된다.
    }
  }

  /// 운행 정보에서 돌아오면 밀린 전송을 이어 보내고 목록을 새로 읽는다.
  Future<void> _open(String id) async {
    await context.push<void>('/trips/$id');
    if (mounted) unawaited(_resume());
  }

  Vehicle? _vehicle(List<Vehicle> vehicles) {
    final manual = ref.watch(manualVehicleProvider);
    final reserved = ref.watch(reservationVehicleProvider).value;
    final last = ref.watch(selectedVehicleProvider);
    for (final id in [manual, reserved, last]) {
      final found = vehicles.where((v) => v.id == id).firstOrNull;
      if (found != null) return found;
    }
    return null;
  }

  Future<void> _start(Vehicle vehicle, PhotoSource source) async {
    try {
      final id = await TripCapture(ref).start(vehicle, source);
      if (id != null && mounted) unawaited(_open(id));
    } on PhotoRejected catch (e) {
      _notify('$e');
    } on PlatformException {
      _notify('사진을 가져오지 못했습니다. 카메라와 사진 권한을 확인하세요');
    }
  }

  Future<void> _arrival(_TripCard card, PhotoSource source) async {
    try {
      final done = await TripCapture(ref).photo(tripId: card.id, phase: 'ARRIVAL', source: source, serverVersion: card.version);
      if (done && mounted) unawaited(_open(card.id));
    } on PhotoRejected catch (e) {
      _notify('$e');
    } on PlatformException {
      _notify('사진을 가져오지 못했습니다. 카메라와 사진 권한을 확인하세요');
    }
  }

  void _notify(String message) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));

  @override
  Widget build(BuildContext context) {
    ref.listen(selectedVehicleProvider, (before, next) {
      if (before != next && next != null) ref.read(manualVehicleProvider.notifier).choose(next);
    });
    ref.listen(outboxProvider, (before, next) {
      if (before != null && (before.items.length > next.items.length || (before.sending && !next.sending))) ref.invalidate(tripListProvider);
    });
    final vehicles = ref.watch(vehiclesProvider);
    final trips = ref.watch(tripListProvider);
    final outbox = ref.watch(outboxProvider);
    final vehicle = vehicles.hasValue ? _vehicle(vehicles.requireValue) : null;

    return Scaffold(
      appBar: AppBar(title: const Text('운행')),
      body: PageBody(
        onRefresh: () async {
          ref.read(outboxProvider.notifier).drain();
          ref.invalidate(vehiclesProvider);
          await ref.refresh(tripListProvider.future).catchError((_) => <Trip>[]);
        },
        bottom: Column(mainAxisSize: MainAxisSize.min, children: [
          FilledButton.icon(
            onPressed: vehicle == null ? null : () => _start(vehicle, PhotoSource.camera),
            icon: const Icon(Icons.photo_camera_outlined, size: 24),
            label: const Text('출발 사진 찍기')),
          const SizedBox(height: 12),
          SecondaryButton(
            label: '사진 선택', icon: Icons.photo_library_outlined,
            onPressed: vehicle == null ? null : () => _start(vehicle, PhotoSource.gallery)),
        ]),
        children: [
          _VehiclePanel(vehicles: vehicles, vehicle: vehicle, onRetry: () => ref.invalidate(vehiclesProvider)),
          const SizedBox(height: sectionGap),
          for (final problem in outbox.problems()) ...[OutboxProblemTile(problem), const SizedBox(height: 12)],
          const Text('진행 중인 운행', style: AppText.section),
          const SizedBox(height: 12),
          ..._tripSection(trips, outbox),
        ]));
  }

  List<Widget> _tripSection(AsyncValue<List<Trip>> trips, OutboxData outbox) {
    if (trips.isLoading && !trips.hasValue) {
      // 서버 목록을 기다리는 동안에도 기기에 저장된 운행은 먼저 보여 준다.
      final local = _cards(const [], outbox);
      return [
        for (final card in local) ...[_CardView(card, onOpen: () => _open(card.id), onArrival: (s) => _arrival(card, s)), const SizedBox(height: 12)],
        const Padding(padding: EdgeInsets.all(32), child: Center(child: CircularProgressIndicator())),
      ];
    }
    final cards = _cards(trips.value ?? const [], outbox);
    return [
      if (trips.hasError) ...[ErrorNote(trips.error!, onRetry: () => ref.invalidate(tripListProvider)), const SizedBox(height: 12)],
      if (cards.isEmpty && !trips.hasError) const EmptyState('진행 중인 운행이 없습니다'),
      for (final card in cards) ...[_CardView(card, onOpen: () => _open(card.id), onArrival: (s) => _arrival(card, s)), const SizedBox(height: 12)],
    ];
  }
}

class _VehiclePanel extends StatelessWidget {
  const _VehiclePanel({required this.vehicles, required this.vehicle, required this.onRetry});
  final AsyncValue<List<Vehicle>> vehicles;
  final Vehicle? vehicle;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    if (vehicles.hasError && !vehicles.hasValue) return ErrorNote(vehicles.error!, onRetry: onRetry);
    final v = vehicle;
    return Panel(
      onTap: () => context.push('/vehicles'),
      child: Row(children: [
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('차량', style: AppText.control),
          const SizedBox(height: 4),
          if (vehicles.isLoading && !vehicles.hasValue)
            const Text('불러오는 중', style: AppText.body)
          else if (v == null)
            const Text('차량을 선택하세요', style: AppText.subtitle)
          else ...[
            Text('${v.plateNo} · ${v.model}', style: AppText.subtitle),
            const SizedBox(height: 8),
            StatusBadge(v.isPersonal ? '개인차량' : '법인차량', tone: v.isPersonal ? Tone.neutral : Tone.info),
          ],
        ])),
        const SizedBox(width: 12),
        const Icon(Icons.chevron_right, color: AppColors.muted),
      ]));
  }
}

class _CardView extends StatelessWidget {
  const _CardView(this.card, {required this.onOpen, required this.onArrival});
  final _TripCard card;
  final VoidCallback onOpen;
  final void Function(PhotoSource) onArrival;

  @override
  Widget build(BuildContext context) {
    final open = onOpen;
    return Panel(
      onTap: open,
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('${card.vehicle.plateNo} · ${card.vehicle.model}', style: AppText.subtitle),
        const SizedBox(height: 4),
        Text('출발 ${formatDateTime(card.startedAt)}', style: AppText.control),
        const SizedBox(height: 12),
        Wrap(spacing: 8, runSpacing: 8, children: [
          if (card.inProgress) const StatusBadge('진행 중', tone: Tone.info),
          if (card.pendingPhoto) const StatusBadge('사진 전송 대기', tone: Tone.warning),
          if (card.missing) const StatusBadge('입력 필요', tone: Tone.warning),
        ]),
        if (card.inProgress && !card.arrivalQueued) ...[
          const SizedBox(height: 16),
          SecondaryButton(label: '도착 사진 찍기', icon: Icons.photo_camera_outlined, onPressed: () => onArrival(PhotoSource.camera)),
          const SizedBox(height: 8),
          SecondaryButton(label: '사진 선택', icon: Icons.photo_library_outlined, onPressed: () => onArrival(PhotoSource.gallery)),
        ],
        if (card.missing) ...[
          const SizedBox(height: 8),
          SecondaryButton(label: '이어서 입력', onPressed: open),
        ],
      ]));
  }
}
