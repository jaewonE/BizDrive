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

enum _VehicleTab { corporate, personal }

class VehicleSelectScreen extends ConsumerStatefulWidget {
  const VehicleSelectScreen({super.key});

  @override
  ConsumerState<VehicleSelectScreen> createState() => _VehicleSelectScreenState();
}

class _VehicleSelectScreenState extends ConsumerState<VehicleSelectScreen> {
  _VehicleTab _tab = _VehicleTab.corporate;

  @override
  void initState() {
    super.initState();
    // 들어올 때마다 사용 상태를 새로 받는다
    Future.microtask(() {
      if (mounted) ref.invalidate(vehiclesProvider);
    });
  }

  Future<void> _pickVehicle(Vehicle vehicle) async {
    await ref.read(selectedVehicleProvider.notifier).select(vehicle.id);
    if (mounted && context.canPop()) context.pop();
  }

  Future<void> _openRegisterPersonal() async {
    final created = await showModalBottomSheet<Vehicle>(
      context: context,
      isScrollControlled: true,
      builder: (_) => const _RegisterPersonalVehicleSheet(),
    );
    if (created == null || !mounted) return;
    ref.invalidate(vehiclesProvider);
    await _pickVehicle(created);
  }

  Future<void> _changeUser() async {
    await ref.read(sessionProvider.notifier).clear();
  }

  Future<void> _refresh() async {
    ref.invalidate(vehiclesProvider);
    await ref.read(vehiclesProvider.future).catchError((_) => <Vehicle>[]);
  }

  @override
  Widget build(BuildContext context) {
    final vehiclesAsync = ref.watch(vehiclesProvider);
    final selectedId = ref.watch(selectedVehicleProvider);

    return Scaffold(
      appBar: AppBar(
        title: const Text('차량 선택'),
        actions: [
          TextButton(
            onPressed: _changeUser,
            child: const Text('사용자 변경'),
          ),
          const SizedBox(width: 8),
        ],
      ),
      body: PageBody(
        onRefresh: _refresh,
        bottom: _tab == _VehicleTab.personal
            ? FilledButton(
                onPressed: _openRegisterPersonal,
                child: const Text('개인차량 등록'),
              )
            : null,
        children: [
          _SegmentedTabs(
            selected: _tab,
            onChanged: (tab) => setState(() => _tab = tab),
          ),
          const SizedBox(height: sectionGap),
          vehiclesAsync.when(
            loading: () => const Padding(
              padding: EdgeInsets.symmetric(vertical: 40),
              child: Center(child: CircularProgressIndicator()),
            ),
            error: (err, _) => ErrorNote(err, onRetry: () => ref.invalidate(vehiclesProvider)),
            data: (all) {
              final items = [
                for (final v in all)
                  if (_tab == _VehicleTab.personal ? v.isPersonal : !v.isPersonal) v,
              ];
              if (items.isEmpty) {
                return EmptyState(
                  _tab == _VehicleTab.personal ? '등록된 개인차량이 없습니다' : '등록된 법인차량이 없습니다',
                );
              }
              return Column(
                children: [
                  for (final v in items) ...[
                    _VehicleTile(
                      vehicle: v,
                      selected: v.id == selectedId,
                      onTap: v.blocked ? null : () => _pickVehicle(v),
                    ),
                    const SizedBox(height: 12),
                  ],
                ],
              );
            },
          ),
        ],
      ),
    );
  }
}

class _SegmentedTabs extends StatelessWidget {
  const _SegmentedTabs({required this.selected, required this.onChanged});
  final _VehicleTab selected;
  final ValueChanged<_VehicleTab> onChanged;

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.all(4),
        decoration: BoxDecoration(
          color: AppColors.blue100,
          borderRadius: BorderRadius.circular(12),
        ),
        child: Row(
          children: [
            Expanded(
              child: _TabButton(
                label: '법인',
                selected: selected == _VehicleTab.corporate,
                onTap: () => onChanged(_VehicleTab.corporate),
              ),
            ),
            const SizedBox(width: 4),
            Expanded(
              child: _TabButton(
                label: '개인',
                selected: selected == _VehicleTab.personal,
                onTap: () => onChanged(_VehicleTab.personal),
              ),
            ),
          ],
        ),
      );
}

class _TabButton extends StatelessWidget {
  const _TabButton({required this.label, required this.selected, required this.onTap});
  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Material(
        color: selected ? AppColors.brand : Colors.transparent,
        borderRadius: BorderRadius.circular(9),
        child: InkWell(
          borderRadius: BorderRadius.circular(9),
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 12),
            child: Center(
              child: Text(
                label,
                style: AppText.button.copyWith(
                  fontSize: 15,
                  color: selected ? Colors.white : AppColors.title,
                ),
              ),
            ),
          ),
        ),
      );
}

class _VehicleTile extends StatelessWidget {
  const _VehicleTile({required this.vehicle, required this.selected, required this.onTap});
  final Vehicle vehicle;
  final bool selected;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tile = _body();
    return vehicle.blocked ? Opacity(opacity: 0.55, child: tile) : tile;
  }

  Widget _body() => Material(
        color: selected ? AppColors.blue100 : AppColors.soft,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(18),
          side: BorderSide(color: selected ? AppColors.brand : AppColors.blue200, width: selected ? 1.5 : 1),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Wrap(
                        spacing: 8,
                        runSpacing: 4,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          Text(vehicle.plateNo, style: AppText.subtitle),
                          StatusBadge(
                            vehicle.isPersonal ? '개인' : '법인',
                            tone: vehicle.isPersonal ? Tone.neutral : Tone.info,
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Text(vehicle.model, style: AppText.body.copyWith(fontSize: 16)),
                      const SizedBox(height: 4),
                      Text('누적 ${formatKm(vehicle.currentOdoKm)}', style: AppText.control),
                      if (vehicle.usage case final usage?) ...[
                        const SizedBox(height: 6),
                        Text(usage.label, style: AppText.control.copyWith(fontWeight: FontWeight.w600, color: AppColors.warningFg)),
                      ],
                    ],
                  ),
                ),
                if (selected) const StatusBadge('선택됨', tone: Tone.success),
              ],
            ),
          ),
        ),
      );
}

class _RegisterPersonalVehicleSheet extends ConsumerStatefulWidget {
  const _RegisterPersonalVehicleSheet();

  @override
  ConsumerState<_RegisterPersonalVehicleSheet> createState() => _RegisterPersonalVehicleSheetState();
}

class _RegisterPersonalVehicleSheetState extends ConsumerState<_RegisterPersonalVehicleSheet> {
  final _plateController = TextEditingController();
  final _modelController = TextEditingController();
  bool _saving = false;
  Object? _error;

  @override
  void dispose() {
    _plateController.dispose();
    _modelController.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final plate = _plateController.text.trim();
    final model = _modelController.text.trim();
    if (plate.isEmpty || model.isEmpty) {
      setState(() => _error = '차량번호와 차종을 입력하세요');
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final json = await ref.read(apiProvider).post('/v1/vehicles', {
        'kind': 'PERSONAL',
        'plate_no': plate,
        'model': model,
      }) as Json;
      final created = Vehicle.fromJson(json);
      if (mounted) Navigator.of(context).pop(created);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final bottomInset = MediaQuery.of(context).viewInsets.bottom;
    return SafeArea(
      child: SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(24, 24, 24, 24 + bottomInset),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Expanded(child: Text('개인차량 등록', style: AppText.section)),
                IconButton(
                  tooltip: '닫기',
                  icon: const Icon(Icons.close),
                  onPressed: _saving ? null : () => Navigator.of(context).pop(),
                ),
              ],
            ),
            const SizedBox(height: 16),
            Labeled(
              label: '차량번호',
              child: TextField(
                controller: _plateController,
                maxLength: 20,
                decoration: const InputDecoration(hintText: '예: 12가3456', counterText: ''),
                textInputAction: TextInputAction.next,
              ),
            ),
            const SizedBox(height: 16),
            Labeled(
              label: '차종',
              child: TextField(
                controller: _modelController,
                maxLength: 60,
                decoration: const InputDecoration(hintText: '예: 아반떼', counterText: ''),
                textInputAction: TextInputAction.done,
                onSubmitted: (_) => _submit(),
              ),
            ),
            if (_error != null) ...[
              const SizedBox(height: 16),
              ErrorNote(_error!),
            ],
            const SizedBox(height: 24),
            FilledButton(
              onPressed: _saving ? null : _submit,
              child: Text(_saving ? '등록 중...' : '등록하고 선택'),
            ),
          ],
        ),
      ),
    );
  }
}
