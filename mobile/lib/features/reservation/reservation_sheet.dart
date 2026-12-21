import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api.dart';
import '../../core/format.dart';
import '../../core/models.dart';
import '../../core/session.dart';
import '../../core/theme.dart';
import '../../core/widgets.dart';

class _OverlapConflict {
  _OverlapConflict({
    required this.message,
    required this.conflicts,
    required this.availableVehicles,
  });

  final String message;
  final List<Reservation> conflicts;
  final List<Vehicle> availableVehicles;
}

/// 예약이 거절돼 시트를 닫을 때 돌려주는 값. 화면이 메시지를 보이고 목록을 새로 받는다.
class ReservationRefused {
  const ReservationRefused(this.message);
  final String message;
}

class ReservationSheet extends ConsumerStatefulWidget {
  const ReservationSheet({
    super.key,
    required this.vehicles,
    required this.initialVehicleId,
    required this.initialStart,
    required this.initialEnd,
    this.existing,
  });

  final List<Vehicle> vehicles;
  final String initialVehicleId;
  final DateTime initialStart;
  final DateTime initialEnd;
  final Reservation? existing;

  @override
  ConsumerState<ReservationSheet> createState() => _ReservationSheetState();
}

class _ReservationSheetState extends ConsumerState<ReservationSheet> {
  late String _vehicleId;
  late DateTime _startsAt;
  late DateTime _endsAt;
  late final TextEditingController _purposeController;
  bool _saving = false;
  Object? _error;
  _OverlapConflict? _overlap;

  bool get _isEdit => widget.existing != null;

  @override
  void initState() {
    super.initState();
    final existing = widget.existing;
    _vehicleId = existing?.vehicle.id ?? widget.initialVehicleId;
    _startsAt = existing?.startsAt ?? widget.initialStart;
    _endsAt = existing?.endsAt ?? widget.initialEnd;
    _purposeController = TextEditingController(text: existing?.purpose ?? '');
  }

  @override
  void dispose() {
    _purposeController.dispose();
    super.dispose();
  }

  Future<void> _pickDateTime({required bool isStart}) async {
    final current = isStart ? _startsAt : _endsAt;
    final date = await showDatePicker(
      context: context,
      initialDate: current,
      firstDate: DateTime(2024),
      lastDate: DateTime(2030),
    );
    if (date == null || !mounted) return;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(current),
    );
    if (time == null || !mounted) return;
    final picked = DateTime(date.year, date.month, date.day, time.hour, time.minute);
    setState(() {
      _error = null;
      _overlap = null;
      if (isStart) {
        _startsAt = picked;
        if (!_endsAt.isAfter(_startsAt)) {
          _endsAt = _startsAt.add(const Duration(hours: 1));
        }
      } else {
        _endsAt = picked;
      }
    });
  }

  Future<void> _submit({String? overrideVehicleId}) async {
    if (_saving) return;
    if (!_endsAt.isAfter(_startsAt)) {
      setState(() {
        _error = '종료 시간은 시작 시간보다 뒤여야 합니다';
        _overlap = null;
      });
      return;
    }

    final targetVehicleId = overrideVehicleId ?? _vehicleId;
    final purpose = _purposeController.text.trim();
    final api = ref.read(apiProvider);

    setState(() {
      _vehicleId = targetVehicleId;
      _saving = true;
      _error = null;
      _overlap = null;
    });

    try {
      final body = <String, dynamic>{
        'vehicle_id': targetVehicleId,
        'starts_at': toIso(_startsAt),
        'ends_at': toIso(_endsAt),
        'purpose': purpose.isEmpty ? null : purpose,
      };
      if (_isEdit) {
        body['version'] = widget.existing!.version;
        await api.patch('/v1/reservations/${widget.existing!.id}', body);
      } else {
        await api.post('/v1/reservations', body);
      }
      if (mounted) Navigator.of(context).pop(true);
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.code == 'VEHICLE_IN_USE') {
        Navigator.of(context).pop(ReservationRefused(e.toString()));
        return;
      }
      if (e.code == 'RESERVATION_OVERLAP') {
        final rawConflicts = (e.body['conflicts'] as List?) ?? const [];
        final rawAvailable = (e.body['available_vehicles'] as List?) ?? const [];
        setState(() {
          _overlap = _OverlapConflict(
            message: e.toString(),
            conflicts: [for (final c in rawConflicts) Reservation.fromJson(c as Json)],
            availableVehicles: [for (final v in rawAvailable) Vehicle.fromJson(v as Json)],
          );
        });
      } else {
        setState(() => _error = e);
      }
    } catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _confirmCancel() async {
    final existing = widget.existing;
    if (existing == null || _saving) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('예약 취소'),
        content: const Text('이 예약을 취소할까요?'),
        actions: [
          TextButton(onPressed: () => Navigator.of(ctx).pop(false), child: const Text('닫기')),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: AppColors.danger,
              minimumSize: const Size(88, 44),
            ),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('취소하기'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    setState(() {
      _saving = true;
      _error = null;
      _overlap = null;
    });
    try {
      await ref.read(apiProvider).post('/v1/reservations/${existing.id}/cancel', {
        'version': existing.version,
        'reason': null,
      });
      if (mounted) Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final bottomInset = MediaQuery.of(context).viewInsets.bottom;
    final dateTimeFormat = DateFormat('yyyy-MM-dd HH:mm');
    final hasVehicle = widget.vehicles.any((v) => v.id == _vehicleId);
    final dropdownValue = hasVehicle ? _vehicleId : (widget.vehicles.isNotEmpty ? widget.vehicles.first.id : null);

    return SafeArea(
      child: SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(24, 24, 24, 24 + bottomInset),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(child: Text(_isEdit ? '예약 변경' : '차량 예약', style: AppText.section)),
                IconButton(
                  tooltip: '닫기',
                  icon: const Icon(Icons.close),
                  onPressed: _saving ? null : () => Navigator.of(context).pop(false),
                ),
              ],
            ),
            const SizedBox(height: 16),
            Labeled(
              label: '차량',
              child: DropdownButtonFormField<String>(
                initialValue: dropdownValue,
                isExpanded: true,
                decoration: const InputDecoration(),
                items: [
                  for (final v in widget.vehicles)
                    DropdownMenuItem(
                      value: v.id,
                      child: Text('${v.plateNo} · ${v.model}', overflow: TextOverflow.ellipsis),
                    ),
                ],
                onChanged: _saving
                    ? null
                    : (value) {
                        if (value == null) return;
                        setState(() {
                          _vehicleId = value;
                          _overlap = null;
                        });
                      },
              ),
            ),
            const SizedBox(height: 16),
            Labeled(
              label: '시작 일시',
              child: _DateTimeField(
                label: dateTimeFormat.format(_startsAt),
                onTap: _saving ? null : () => _pickDateTime(isStart: true),
              ),
            ),
            const SizedBox(height: 12),
            Labeled(
              label: '종료 일시',
              child: _DateTimeField(
                label: dateTimeFormat.format(_endsAt),
                onTap: _saving ? null : () => _pickDateTime(isStart: false),
              ),
            ),
            const SizedBox(height: 16),
            Labeled(
              label: '목적',
              child: TextField(
                controller: _purposeController,
                enabled: !_saving,
                decoration: const InputDecoration(hintText: '예: 거래처 방문'),
                textInputAction: TextInputAction.done,
              ),
            ),
            if (_error != null) ...[
              const SizedBox(height: 16),
              ErrorNote(_error!),
            ],
            if (_overlap != null) ...[
              const SizedBox(height: 16),
              _OverlapPanel(
                overlap: _overlap!,
                busy: _saving,
                onPickAvailable: (vehicleId) => _submit(overrideVehicleId: vehicleId),
              ),
            ],
            const SizedBox(height: 24),
            FilledButton(
              onPressed: _saving || dropdownValue == null ? null : () => _submit(),
              child: Text(_saving ? '저장 중...' : (_isEdit ? '예약 변경' : '예약하기')),
            ),
            if (_isEdit) ...[
              const SizedBox(height: 12),
              SizedBox(
                width: double.infinity,
                child: FilledButton(
                  style: FilledButton.styleFrom(
                    backgroundColor: AppColors.danger,
                    foregroundColor: Colors.white,
                  ),
                  onPressed: _saving ? null : _confirmCancel,
                  child: const Text('예약 취소'),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _DateTimeField extends StatelessWidget {
  const _DateTimeField({required this.label, required this.onTap});
  final String label;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Material(
        color: Colors.white.withValues(alpha: 0.7),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
          side: const BorderSide(color: Color(0x87A3C4EF)),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 16),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    label,
                    style: AppText.body.copyWith(
                      fontSize: 16,
                      fontFeatures: const [FontFeature.tabularFigures()],
                    ),
                  ),
                ),
                const Icon(Icons.calendar_today_outlined, size: 18, color: AppColors.muted),
              ],
            ),
          ),
        ),
      );
}

class _OverlapPanel extends StatelessWidget {
  const _OverlapPanel({
    required this.overlap,
    required this.busy,
    required this.onPickAvailable,
  });

  final _OverlapConflict overlap;
  final bool busy;
  final ValueChanged<String> onPickAvailable;

  @override
  Widget build(BuildContext context) => Container(
        width: double.infinity,
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: AppColors.dangerBg,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: AppColors.danger.withValues(alpha: 0.3)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              overlap.message,
              style: AppText.label.copyWith(color: AppColors.dangerFg),
            ),
            if (overlap.conflicts.isNotEmpty) ...[
              const SizedBox(height: 12),
              Text('겹친 예약', style: AppText.control.copyWith(color: AppColors.dangerFg, fontWeight: FontWeight.w600)),
              const SizedBox(height: 4),
              for (final c in overlap.conflicts)
                Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Text(
                    '${c.employee.name} · ${formatDateTime(c.startsAt)} ~ ${formatDateTime(c.endsAt)}',
                    style: AppText.control.copyWith(
                      color: AppColors.dangerFg,
                      fontFeatures: const [FontFeature.tabularFigures()],
                    ),
                  ),
                ),
            ],
            const SizedBox(height: 12),
            Text(
              '같은 시간 빈 차량',
              style: AppText.control.copyWith(color: AppColors.title, fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 8),
            if (overlap.availableVehicles.isEmpty)
              Text('같은 시간에 비어 있는 다른 차량이 없습니다', style: AppText.control.copyWith(color: AppColors.dangerFg))
            else
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final v in overlap.availableVehicles)
                    FilledButton(
                      style: FilledButton.styleFrom(
                        backgroundColor: AppColors.blue100,
                        foregroundColor: AppColors.brand,
                        minimumSize: const Size(0, 44),
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                      ),
                      onPressed: busy ? null : () => onPickAvailable(v.id),
                      child: Text('${v.plateNo} · ${v.model}'),
                    ),
                ],
              ),
          ],
        ),
      );
}
