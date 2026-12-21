import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api.dart';
import '../../core/format.dart';
import '../../core/models.dart';
import '../../core/session.dart';
import '../../core/theme.dart';
import '../../core/widgets.dart';

class RecordsState {
  const RecordsState({
    this.items = const [],
    this.total = 0,
    this.page = 0,
    this.loading = false,
    this.loadingMore = false,
    this.error,
  });

  final List<Trip> items;
  final int total;
  final int page;
  final bool loading;
  final bool loadingMore;
  final Object? error;

  bool get hasMore => items.length < total;

  RecordsState copyWith({
    List<Trip>? items,
    int? total,
    int? page,
    bool? loading,
    bool? loadingMore,
    Object? error,
    bool clearError = false,
  }) => RecordsState(
        items: items ?? this.items,
        total: total ?? this.total,
        page: page ?? this.page,
        loading: loading ?? this.loading,
        loadingMore: loadingMore ?? this.loadingMore,
        error: clearError ? null : (error ?? this.error),
      );
}

class RecordsController extends Notifier<RecordsState> {
  static const pageSize = 20;

  @override
  RecordsState build() {
    Future.microtask(refresh);
    return const RecordsState(loading: true);
  }

  Future<void> refresh() async {
    state = state.copyWith(loading: true, loadingMore: false, clearError: true);
    try {
      final json = await ref.read(apiProvider).get('/v1/trips', {
        'sort': 'newest',
        'page': '1',
        'page_size': '$pageSize',
      }) as Json;
      final items = [for (final row in json['items'] as List) Trip.fromJson(row as Json)];
      final total = json['total'] as int;
      if (!ref.mounted) return;
      state = RecordsState(items: items, total: total, page: 1);
    } catch (e) {
      if (!ref.mounted) return;
      state = state.copyWith(loading: false, error: e);
    }
  }

  Future<void> loadMore() async {
    if (state.loading || state.loadingMore || !state.hasMore) return;
    final nextPage = state.page + 1;
    state = state.copyWith(loadingMore: true, clearError: true);
    try {
      final json = await ref.read(apiProvider).get('/v1/trips', {
        'sort': 'newest',
        'page': '$nextPage',
        'page_size': '$pageSize',
      }) as Json;
      final more = [for (final row in json['items'] as List) Trip.fromJson(row as Json)];
      final total = json['total'] as int;
      if (!ref.mounted) return;
      state = state.copyWith(
        items: [...state.items, ...more],
        total: total,
        page: nextPage,
        loadingMore: false,
      );
    } catch (e) {
      if (!ref.mounted) return;
      state = state.copyWith(loadingMore: false, error: e);
    }
  }
}

final recordsProvider = NotifierProvider.autoDispose<RecordsController, RecordsState>(RecordsController.new);

class RecordsScreen extends ConsumerWidget {
  const RecordsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(recordsProvider);
    final controller = ref.read(recordsProvider.notifier);

    return Scaffold(
      appBar: AppBar(title: const Text('기록')),
      body: PageBody(
        onRefresh: controller.refresh,
        children: [
          if (state.loading && state.items.isEmpty)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 48),
              child: Center(child: CircularProgressIndicator()),
            )
          else if (state.error != null && state.items.isEmpty)
            ErrorNote(state.error!, onRetry: controller.refresh)
          else if (state.items.isEmpty)
            const EmptyState('운행 기록이 없습니다')
          else ...[
            if (state.error != null) ...[
              ErrorNote(state.error!, onRetry: state.hasMore ? controller.loadMore : controller.refresh),
              const SizedBox(height: 16),
            ],
            for (final trip in state.items) ...[
              _TripRecordCard(
                trip: trip,
                onTap: () => context.push('/trips/${trip.id}'),
              ),
              const SizedBox(height: 12),
            ],
            if (state.hasMore) ...[
              const SizedBox(height: 4),
              SecondaryButton(
                label: state.loadingMore ? '불러오는 중...' : '더 불러오기',
                onPressed: state.loadingMore ? null : controller.loadMore,
              ),
            ],
          ],
        ],
      ),
    );
  }
}

class _TripRecordCard extends StatelessWidget {
  const _TripRecordCard({required this.trip, required this.onTap});
  final Trip trip;
  final VoidCallback onTap;

  String _routeLabel() {
    final origin = trip.origin?.trim();
    final destination = trip.destination?.trim();
    final from = (origin == null || origin.isEmpty) ? '출발지 미입력' : origin;
    final to = (destination == null || destination.isEmpty) ? '목적지 미입력' : destination;
    if (trip.waypoints.isNotEmpty) {
      return '$from → ${trip.waypoints.join(' → ')} → $to';
    }
    return '$from → $to';
  }

  @override
  Widget build(BuildContext context) {
    final pendingUpload = trip.pendingUploadPhases.isNotEmpty;
    final warningCount = trip.issues.where((i) => i.severity == 'WARNING' || i.severity == 'ERROR').length;
    final hasError = trip.issues.any((i) => i.severity == 'ERROR');

    final (reviewLabel, reviewTone) = trip.confirmed
        ? ('확인됨', Tone.success)
        : (trip.inProgress ? ('운행 중', Tone.info) : ('미확인', Tone.neutral));

    return Panel(
      onTap: onTap,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            spacing: 8,
            runSpacing: 6,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              StatusBadge(
                trip.vehicle.isPersonal ? '개인' : '법인',
                tone: trip.vehicle.isPersonal ? Tone.neutral : Tone.info,
              ),
              Text(trip.vehicle.plateNo, style: AppText.subtitle),
              Text(trip.vehicle.model, style: AppText.control),
            ],
          ),
          const SizedBox(height: 10),
          Text(_routeLabel(), style: AppText.body.copyWith(fontSize: 16)),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                formatDateTime(trip.startedAt),
                style: AppText.control.copyWith(fontFeatures: const [FontFeature.tabularFigures()]),
              ),
              Text(
                formatKm(trip.distanceKm),
                style: AppText.label.copyWith(fontFeatures: const [FontFeature.tabularFigures()]),
              ),
              if (pendingUpload) const StatusBadge('사진 전송 대기', tone: Tone.warning),
              StatusBadge(reviewLabel, tone: reviewTone),
              if (warningCount > 0)
                StatusBadge(
                  '경고 $warningCount건',
                  tone: hasError ? Tone.danger : Tone.warning,
                ),
            ],
          ),
        ],
      ),
    );
  }
}
