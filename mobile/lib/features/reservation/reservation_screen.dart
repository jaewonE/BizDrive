import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api.dart';
import '../../core/format.dart';
import '../../core/models.dart';
import '../../core/selected_vehicle.dart';
import '../../core/session.dart';
import '../../core/theme.dart';
import '../../core/widgets.dart';
import 'reservation_sheet.dart';

class SelectedDate extends Notifier<DateTime> {
  @override
  DateTime build() {
    final now = DateTime.now();
    return DateTime(now.year, now.month, now.day);
  }

  void setDate(DateTime date) {
    state = DateTime(date.year, date.month, date.day);
  }

  void shiftDays(int delta) {
    state = state.add(Duration(days: delta));
  }
}

final reservationDateProvider = NotifierProvider<SelectedDate, DateTime>(SelectedDate.new);

final reservationsProvider = FutureProvider.autoDispose<List<Reservation>>((ref) async {
  final day = ref.watch(reservationDateProvider);
  final from = DateTime(day.year, day.month, day.day);
  final to = from.add(const Duration(days: 1));
  // 예약 시각이 지나며 출발 대기·미이용으로 바뀌는 것을 화면을 연 채로 볼 수 있게 주기적으로 다시 받는다
  final timer = Timer(const Duration(seconds: 5), ref.invalidateSelf);
  ref.onDispose(timer.cancel);
  final rows = await ref.watch(apiProvider).get('/v1/reservations', {
    'from': toIso(from),
    'to': toIso(to),
  }) as List;
  return [for (final row in rows) Reservation.fromJson(row as Json)];
});

String _formatKoreanDate(DateTime date) {
  const weekdays = ['월', '화', '수', '목', '금', '토', '일'];
  final weekday = weekdays[date.weekday - 1];
  return '${DateFormat('yyyy.MM.dd').format(date)} ($weekday)';
}

String _formatTimeRange(DateTime start, DateTime end, DateTime day) {
  final timeFmt = DateFormat('HH:mm');
  final sameDay = start.year == day.year &&
      start.month == day.month &&
      start.day == day.day &&
      end.year == day.year &&
      end.month == day.month &&
      end.day == day.day;
  if (sameDay) {
    return '${timeFmt.format(start)}~${timeFmt.format(end)}';
  }
  return '${formatDateTime(start)}~${formatDateTime(end)}';
}

class ReservationScreen extends ConsumerWidget {
  const ReservationScreen({super.key});

  Future<void> _pickDate(BuildContext context, WidgetRef ref, DateTime current) async {
    final picked = await showDatePicker(
      context: context,
      initialDate: current,
      firstDate: DateTime(2024),
      lastDate: DateTime(2030),
    );
    if (picked != null) {
      ref.read(reservationDateProvider.notifier).setDate(picked);
    }
  }

  Future<void> _openSheet(
    BuildContext context,
    WidgetRef ref, {
    required List<Vehicle> corporateVehicles,
    required String vehicleId,
    required DateTime start,
    required DateTime end,
    Reservation? existing,
  }) async {
    final saved = await showModalBottomSheet<Object>(
      context: context,
      isScrollControlled: true,
      builder: (_) => ReservationSheet(
        vehicles: corporateVehicles,
        initialVehicleId: vehicleId,
        initialStart: start,
        initialEnd: end,
        existing: existing,
      ),
    );
    if (saved == true) {
      ref.invalidate(reservationsProvider);
    } else if (saved is ReservationRefused) {
      // 그 사이 운행이 시작됐다. 안내하고 목록을 새로 받아 첫 화면으로 돌아온다.
      ref.invalidate(vehiclesProvider);
      ref.invalidate(reservationsProvider);
      if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(saved.message)));
    }
  }

  Future<void> _refresh(WidgetRef ref) async {
    ref.invalidate(vehiclesProvider);
    ref.invalidate(reservationsProvider);
    await ref.read(reservationsProvider.future).catchError((_) => <Reservation>[]);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final day = ref.watch(reservationDateProvider);
    final vehiclesAsync = ref.watch(vehiclesProvider);
    final reservationsAsync = ref.watch(reservationsProvider);
    final myEmployeeId = ref.watch(sessionProvider)?.employeeId;

    final corporateVehicles = vehiclesAsync.value
            ?.where((v) => !v.isPersonal)
            .toList() ??
        const <Vehicle>[];
    // 운행 중인 차량은 예약할 수 없다. 목록에는 남겨 두되 예약 창의 차량 선택에서는 뺀다.
    final reservable = [for (final v in corporateVehicles) if (v.usage?.inUse != true) v];

    return Scaffold(
      appBar: AppBar(title: const Text('예약')),
      body: PageBody(
        onRefresh: () => _refresh(ref),
        bottom: reservable.isEmpty
            ? null
            : FilledButton(
                onPressed: () {
                  final start = DateTime(day.year, day.month, day.day, 9);
                  final end = start.add(const Duration(hours: 1));
                  _openSheet(
                    context,
                    ref,
                    corporateVehicles: reservable,
                    vehicleId: reservable.first.id,
                    start: start,
                    end: end,
                  );
                },
                child: const Text('예약하기'),
              ),
        children: [
          _DateHeader(
            day: day,
            onPrev: () => ref.read(reservationDateProvider.notifier).shiftDays(-1),
            onNext: () => ref.read(reservationDateProvider.notifier).shiftDays(1),
            onPickDate: () => _pickDate(context, ref, day),
            onToday: () => ref.read(reservationDateProvider.notifier).setDate(DateTime.now()),
          ),
          const SizedBox(height: sectionGap),
          // 주기적으로 다시 받을 때는 이전 목록을 그대로 두어 깜빡이거나 스크롤이 처음으로 가지 않게 한다
          if ((vehiclesAsync.isLoading && !vehiclesAsync.isRefreshing) || (reservationsAsync.isLoading && !reservationsAsync.isRefreshing))
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 48),
              child: Center(child: CircularProgressIndicator()),
            )
          else if (vehiclesAsync.hasError)
            ErrorNote(vehiclesAsync.error!, onRetry: () => ref.invalidate(vehiclesProvider))
          else if (reservationsAsync.hasError)
            ErrorNote(reservationsAsync.error!, onRetry: () => ref.invalidate(reservationsProvider))
          else if (corporateVehicles.isEmpty)
            const EmptyState('예약 가능한 법인차량이 없습니다')
          else ...[
            for (final vehicle in corporateVehicles) ...[
              _VehicleDayCard(
                day: day,
                vehicle: vehicle,
                myEmployeeId: myEmployeeId,
                reservations: [
                  for (final r in reservationsAsync.value ?? const <Reservation>[])
                    if (r.vehicle.id == vehicle.id && r.status != 'CANCELLED') r,
                ]..sort((a, b) => a.startsAt.compareTo(b.startsAt)),
                onTapEmptyHour: vehicle.usage?.inUse == true ? (_) {} : (hour) {
                  final start = DateTime(day.year, day.month, day.day, hour);
                  final end = start.add(const Duration(hours: 1));
                  _openSheet(
                    context,
                    ref,
                    corporateVehicles: reservable,
                    vehicleId: vehicle.id,
                    start: start,
                    end: end,
                  );
                },
                onTapMyReservation: (r) => _openSheet(
                  context,
                  ref,
                  corporateVehicles: corporateVehicles,
                  vehicleId: r.vehicle.id,
                  start: r.startsAt,
                  end: r.endsAt,
                  existing: r,
                ),
              ),
              const SizedBox(height: 16),
            ],
          ],
        ],
      ),
    );
  }
}

class _DateHeader extends StatelessWidget {
  const _DateHeader({
    required this.day,
    required this.onPrev,
    required this.onNext,
    required this.onPickDate,
    required this.onToday,
  });

  final DateTime day;
  final VoidCallback onPrev;
  final VoidCallback onNext;
  final VoidCallback onPickDate;
  final VoidCallback onToday;

  @override
  Widget build(BuildContext context) => Panel(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        child: Row(
          children: [
            IconButton(
              tooltip: '이전 날',
              onPressed: onPrev,
              icon: const Icon(Icons.chevron_left),
            ),
            Expanded(
              child: InkWell(
                borderRadius: BorderRadius.circular(10),
                onTap: onPickDate,
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 8),
                  child: Center(
                    child: Text(
                      _formatKoreanDate(day),
                      style: AppText.subtitle.copyWith(fontFeatures: const [FontFeature.tabularFigures()]),
                    ),
                  ),
                ),
              ),
            ),
            TextButton(onPressed: onToday, child: const Text('오늘')),
            IconButton(
              tooltip: '다음 날',
              onPressed: onNext,
              icon: const Icon(Icons.chevron_right),
            ),
          ],
        ),
      );
}

class _VehicleDayCard extends StatelessWidget {
  const _VehicleDayCard({
    required this.day,
    required this.vehicle,
    required this.myEmployeeId,
    required this.reservations,
    required this.onTapEmptyHour,
    required this.onTapMyReservation,
  });

  final DateTime day;
  final Vehicle vehicle;
  final String? myEmployeeId;
  final List<Reservation> reservations;
  final ValueChanged<int> onTapEmptyHour;
  final ValueChanged<Reservation> onTapMyReservation;

  static const _hours = [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19];

  Reservation? _findReservationForHour(int hour) {
    final slotStart = DateTime(day.year, day.month, day.day, hour);
    final slotEnd = slotStart.add(const Duration(hours: 1));
    for (final r in reservations) {
      if (r.startsAt.isBefore(slotEnd) && r.endsAt.isAfter(slotStart)) {
        return r;
      }
    }
    return null;
  }

  @override
  Widget build(BuildContext context) => Panel(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: 8,
              runSpacing: 4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Text(vehicle.plateNo, style: AppText.subtitle),
                Text(vehicle.model, style: AppText.control),
                if (vehicle.usage case final usage? when usage.inUse)
                  StatusBadge('운행 중 · ${usage.employeeName}', tone: Tone.warning),
              ],
            ),
            const SizedBox(height: 12),
            if (reservations.isEmpty)
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: Text('예약 없음', style: AppText.control),
              )
            else ...[
              for (final r in reservations) ...[
                _ReservationRow(
                  day: day,
                  reservation: r,
                  isMine: r.employee.id == myEmployeeId,
                  onTap: r.employee.id == myEmployeeId ? () => onTapMyReservation(r) : null,
                ),
                const SizedBox(height: 8),
              ],
              const SizedBox(height: 4),
            ],
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [
                for (final hour in _hours)
                  _HourSlot(
                    hour: hour,
                    reservation: _findReservationForHour(hour),
                    isMine: _findReservationForHour(hour)?.employee.id == myEmployeeId,
                    onTap: () {
                      final r = _findReservationForHour(hour);
                      if (r == null) {
                        onTapEmptyHour(hour);
                      } else if (r.employee.id == myEmployeeId) {
                        onTapMyReservation(r);
                      }
                    },
                  ),
              ],
            ),
          ],
        ),
      );
}

class _ReservationRow extends StatelessWidget {
  const _ReservationRow({
    required this.day,
    required this.reservation,
    required this.isMine,
    required this.onTap,
  });

  final DateTime day;
  final Reservation reservation;
  final bool isMine;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final bg = isMine ? AppColors.infoBg : AppColors.page;
    final border = isMine ? AppColors.blue300 : AppColors.blue200;

    return Material(
      color: bg,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: border),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Wrap(
                spacing: 8,
                runSpacing: 4,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  Text(
                    reservation.employee.name,
                    style: AppText.label.copyWith(fontWeight: FontWeight.w600),
                  ),
                  Text(
                    _formatTimeRange(reservation.startsAt, reservation.endsAt, day),
                    style: AppText.control.copyWith(
                      color: AppColors.body,
                      fontFeatures: const [FontFeature.tabularFigures()],
                    ),
                  ),
                  if (isMine) const StatusBadge('내 예약', tone: Tone.info),
                  if (reservation.useState == 'WAITING') const StatusBadge('출발 대기', tone: Tone.warning),
                  if (reservation.useState == 'UNUSED') const StatusBadge('미이용', tone: Tone.neutral),
                ],
              ),
              if (reservation.purpose != null && reservation.purpose!.trim().isNotEmpty) ...[
                const SizedBox(height: 2),
                Text(reservation.purpose!, style: AppText.control),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class _HourSlot extends StatelessWidget {
  const _HourSlot({
    required this.hour,
    required this.reservation,
    required this.isMine,
    required this.onTap,
  });

  final int hour;
  final Reservation? reservation;
  final bool isMine;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final occupied = reservation != null;
    final bg = !occupied
        ? Colors.white.withValues(alpha: 0.75)
        : (isMine ? AppColors.brand : AppColors.blue100);
    final fg = !occupied
        ? AppColors.title
        : (isMine ? Colors.white : AppColors.muted);
    final border = !occupied ? AppColors.blue200 : (isMine ? AppColors.brand : AppColors.blue200);
    final hourText = '${hour.toString().padLeft(2, '0')}:00';

    return Semantics(
      button: !occupied || isMine,
      label: occupied
          ? '$hourText ${reservation!.employee.name} 예약'
          : '$hourText 빈 시간 예약',
      child: Material(
        color: bg,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(9),
          side: BorderSide(color: border),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: (!occupied || isMine) ? onTap : null,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  hourText,
                  style: AppText.control.copyWith(
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                    color: fg,
                    fontFeatures: const [FontFeature.tabularFigures()],
                  ),
                ),
                Text(
                  occupied ? reservation!.employee.name : '빈 칸',
                  style: AppText.control.copyWith(
                    fontSize: 11,
                    color: fg,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
