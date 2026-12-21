import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api.dart';
import '../../core/format.dart';
import '../../core/models.dart';
import '../../core/selected_vehicle.dart';
import '../../core/session.dart';
import '../../core/theme.dart';
import '../../core/widgets.dart';
import 'outbox.dart';
import 'outbox_widgets.dart';
import 'trip_support.dart';

/// 홈에 보이는 운행 한 건. 서버에 아직 닿지 않은 운행은 기기에 저장된 내용으로 만든다.
class _TripCard {
  const _TripCard({
    required this.id, required this.vehicle, required this.startedAt, required this.inProgress,
    required this.moving, required this.pendingPhoto, required this.arrivalQueued, required this.missing, this.version,
  });
  final String id;
  final Vehicle vehicle;
  final DateTime startedAt;
  final bool inProgress, moving, pendingPhoto, arrivalQueued;
  /// 비어 있는 항목 이름. 서버에 닿지 않은 운행은 무엇이 빠졌는지 모르므로 빈 목록이다.
  final List<String> missing;
  final int? version;
}

const _missingLabels = {
  'origin': '출발지', 'destination': '목적지', 'project': '프로젝트', 'departure_odo_km': '출발 ODO',
  'arrival_odo_km': '도착 ODO', 'fuel_cost': '유류비', 'toll': '통행료',
};

List<_TripCard> _cards(List<Trip> trips, OutboxData outbox, Set<String> movingIds) {
  final onServer = {for (final t in trips) t.id};
  return [
    for (final item in outbox.items)
      if (item.kind == OutboxKind.start && !onServer.contains(item.tripId))
        () {
          final arrivalQueued = outbox.photoItem(item.tripId, 'ARRIVAL') != null;
          return _TripCard(
            id: item.tripId, vehicle: Vehicle.fromJson(item.data['vehicle'] as Json),
            startedAt: DateTime.parse(item.data['started_at'] as String).toLocal(),
            inProgress: true, moving: !arrivalQueued && movingIds.contains(item.tripId),
            pendingPhoto: true, arrivalQueued: arrivalQueued, missing: const []);
        }(),
    for (final t in trips)
      if (t.status != 'CANCELLED' && !t.confirmed && (t.inProgress || t.missingFields.isNotEmpty || t.pendingUploadPhases.isNotEmpty))
        () {
          final arrivalQueued = outbox.photoItem(t.id, 'ARRIVAL') != null;
          return _TripCard(
            id: t.id, vehicle: t.vehicle, startedAt: t.startedAt, inProgress: t.inProgress,
            moving: t.inProgress && !arrivalQueued && movingIds.contains(t.id), version: t.version,
            pendingPhoto: t.pendingUploadPhases.isNotEmpty || outbox.hasPhotoFor(t.id),
            arrivalQueued: arrivalQueued, missing: [for (final f in t.missingFields) _missingLabels[f] ?? f]);
        }(),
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
    ref.invalidate(vehiclesProvider);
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

  Future<void> _pickStartPhoto(Vehicle vehicle) async {
    final source = await showModalBottomSheet<PhotoSource>(
      context: context,
      builder: (context) => SafeArea(
        top: false,
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(pagePadding),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text('출발 사진', style: AppText.section),
              const SizedBox(height: 16),
              FilledButton.icon(
                onPressed: () => Navigator.of(context).pop(PhotoSource.camera),
                icon: const Icon(Icons.photo_camera_outlined, size: 20),
                label: const Text('사진 찍기'),
              ),
              const SizedBox(height: 12),
              SecondaryButton(
                label: '사진 선택',
                icon: Icons.photo_library_outlined,
                onPressed: () => Navigator.of(context).pop(PhotoSource.gallery),
              ),
            ],
          ),
        ),
      ),
    );
    if (source != null && mounted) await _start(vehicle, source);
  }

  Future<void> _start(Vehicle vehicle, PhotoSource source) async {
    try {
      final id = await TripCapture(ref).start(vehicle, source);
      if (id != null && mounted && !ref.read(startRefusalsProvider.notifier).wasRefused(id)) unawaited(_open(id));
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
    ref.listen(tripListProvider, (_, next) {
      if (next.hasValue) unawaited(ref.read(movingTripsProvider.notifier).prune(next.requireValue));
    });
    final vehicles = ref.watch(vehiclesProvider);
    final trips = ref.watch(tripListProvider);
    final outbox = ref.watch(outboxProvider);
    final movingIds = ref.watch(movingTripsProvider);
    final vehicle = vehicles.hasValue ? _vehicle(vehicles.requireValue) : null;
    final hasMovingTrip = _cards(trips.value ?? const [], outbox, movingIds).any((c) => c.moving);
    final onStart = vehicle == null || vehicle.blocked ? null : () => _pickStartPhoto(vehicle);

    return Scaffold(
      appBar: AppBar(
        title: Row(
          children: [
            const Text('운행'),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                ref.watch(sessionProvider)?.name ?? '',
                style: AppText.control,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                textAlign: TextAlign.end,
              ),
            ),
          ],
        ),
      ),
      body: PageBody(
        onRefresh: () async {
          ref.read(outboxProvider.notifier).drain();
          ref.invalidate(vehiclesProvider);
          await ref.refresh(tripListProvider.future).catchError((_) => <Trip>[]);
        },
        bottom: hasMovingTrip
            ? SecondaryButton(label: '운행 시작', onPressed: onStart)
            : FilledButton(onPressed: onStart, child: const Text('운행 시작')),
        children: [
          _VehiclePanel(vehicles: vehicles, vehicle: vehicle, onRetry: () => ref.invalidate(vehiclesProvider)),
          const SizedBox(height: sectionGap),
          for (final problem in outbox.problems()) ...[OutboxProblemTile(problem), const SizedBox(height: 12)],
          const Text('진행 중인 운행', style: AppText.section),
          const SizedBox(height: 12),
          ..._tripSection(trips, outbox, movingIds),
        ]));
  }

  List<Widget> _tripSection(AsyncValue<List<Trip>> trips, OutboxData outbox, Set<String> movingIds) {
    if (trips.isLoading && !trips.hasValue) {
      // 서버 목록을 기다리는 동안에도 기기에 저장된 운행은 먼저 보여 준다.
      final local = _cards(const [], outbox, movingIds);
      return [
        for (final card in local) ...[_CardView(card, onOpen: () => _open(card.id), onArrival: (s) => _arrival(card, s)), const SizedBox(height: 12)],
        const Padding(padding: EdgeInsets.all(32), child: Center(child: CircularProgressIndicator())),
      ];
    }
    final cards = _cards(trips.value ?? const [], outbox, movingIds);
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
            if (v.usage case final usage?) ...[
              const SizedBox(height: 8),
              Text('${usage.label}. 운행을 시작할 수 없습니다', style: AppText.control.copyWith(fontWeight: FontWeight.w600, color: AppColors.warningFg)),
            ],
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
    final routeStage = card.inProgress && !card.arrivalQueued && !card.moving;
    return Panel(
      onTap: open,
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('${card.vehicle.plateNo} · ${card.vehicle.model}', style: AppText.subtitle),
        const SizedBox(height: 4),
        Text('출발 ${formatDateTime(card.startedAt)}', style: AppText.control),
        const SizedBox(height: 12),
        Wrap(spacing: 8, runSpacing: 8, children: [
          if (card.moving)
            const StatusBadge('이동 중', tone: Tone.info)
          else if (card.inProgress)
            const StatusBadge('진행 중', tone: Tone.info),
          if (card.pendingPhoto) const StatusBadge('사진 전송 대기', tone: Tone.warning),
          if (!card.moving && card.missing.isNotEmpty) const StatusBadge('입력 필요', tone: Tone.warning),
        ]),
        if (!card.moving && card.missing.isNotEmpty) ...[
          const SizedBox(height: 8),
          Text('빠진 항목: ${card.missing.join(', ')}', style: AppText.control),
        ],
        if (card.moving) ...[
          const SizedBox(height: 16),
          _ActionPair(
            first: _TripActionButton(
              label: '도착 사진 찍기',
              icon: Icons.photo_camera_outlined,
              primary: true,
              onPressed: () => onArrival(PhotoSource.camera),
            ),
            second: _TripActionButton(
              label: '도착 사진 선택',
              icon: Icons.photo_library_outlined,
              onPressed: () => onArrival(PhotoSource.gallery),
            ),
          ),
        ] else if (routeStage || card.missing.isNotEmpty || card.pendingPhoto) ...[
          const SizedBox(height: 12),
          SecondaryButton(label: '이어서 입력', onPressed: open),
        ],
      ]));
  }
}

/// 두 버튼을 한 줄에 나란히 배치한다. 폭이 좁거나 글자를 크게 키우면 세로로 쌓는다.
class _ActionPair extends StatelessWidget {
  const _ActionPair({required this.first, required this.second});
  final Widget first;
  final Widget second;

  @override
  Widget build(BuildContext context) {
    final textScale = MediaQuery.textScalerOf(context).scale(16) / 16;
    return LayoutBuilder(builder: (context, constraints) {
      if (textScale >= 1.4 || constraints.maxWidth < 300) {
        return Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [first, const SizedBox(height: 8), second],
        );
      }
      return Row(
        children: [
          Expanded(child: first),
          const SizedBox(width: 8),
          Expanded(child: second),
        ],
      );
    });
  }
}

class _TripActionButton extends StatelessWidget {
  const _TripActionButton({
    required this.label,
    required this.icon,
    required this.onPressed,
    this.primary = false,
  });

  final String label;
  final IconData icon;
  final VoidCallback? onPressed;
  final bool primary;

  @override
  Widget build(BuildContext context) {
    final style = FilledButton.styleFrom(
      minimumSize: const Size(0, 52),
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 12),
      backgroundColor: primary ? AppColors.brand : AppColors.blue100,
      foregroundColor: primary ? Colors.white : AppColors.title,
    );
    return FilledButton(
      style: style,
      onPressed: onPressed,
      child: FittedBox(
        fit: BoxFit.scaleDown,
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 20),
            const SizedBox(width: 6),
            Text(label, maxLines: 1, softWrap: false),
          ],
        ),
      ),
    );
  }
}
