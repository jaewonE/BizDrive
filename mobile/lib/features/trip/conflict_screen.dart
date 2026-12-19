import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api.dart';
import '../../core/format.dart';
import '../../core/models.dart';
import '../../core/session.dart';
import '../../core/theme.dart';
import '../../core/widgets.dart';
import 'outbox.dart';

/// 다른 사람이 먼저 고친 항목을 내 입력과 최신 값 중에서 고른다. 사진과 입력은 기기에 남아 있다.
class OutboxConflictScreen extends ConsumerStatefulWidget {
  const OutboxConflictScreen({super.key, required this.itemId});
  final String itemId;

  @override
  ConsumerState<OutboxConflictScreen> createState() => _State();
}

class _State extends ConsumerState<OutboxConflictScreen> {
  Trip? _latest;
  Object? _error;
  Set<String> _mine = {};
  bool _initialized = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _load());
  }

  OutboxItem? get _item => ref.read(outboxProvider).items.where((i) => i.id == widget.itemId).firstOrNull;

  Future<void> _load() async {
    final item = _item;
    if (item == null) return;
    setState(() => _error = null);
    try {
      final trip = Trip.fromJson(await ref.read(apiProvider).get('/v1/trips/${item.tripId}') as Json);
      if (!mounted) return;
      setState(() {
        _latest = trip;
        if (!_initialized) {
          _mine = {for (final key in _differing(item, trip)) key};
          _initialized = true;
        }
      });
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  List<String> _differing(OutboxItem item, Trip trip) =>
      [for (final e in item.fields.entries) if (tripFieldText(trip, item, e.key) != fieldValueText(e.value, e.key)) e.key];

  String _show(String key, String? text, {Json? project}) {
    if (text == null) return '비어 있음';
    return switch (key) {
      'started_at' || 'ended_at' => formatDateTime(DateTime.parse(text).toLocal()),
      'departure_odo_km' || 'arrival_odo_km' => formatKm(int.tryParse(text)),
      'fuel_cost' || 'toll' => formatWon(int.tryParse(text)),
      'project_id' => project == null ? '프로젝트' : '${project['code']} ${project['name']}',
      _ => text,
    };
  }

  @override
  Widget build(BuildContext context) {
    final item = ref.watch(outboxProvider).items.where((i) => i.id == widget.itemId).firstOrNull;
    if (item == null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && Navigator.of(context).canPop()) Navigator.of(context).pop();
      });
      return const Scaffold();
    }
    final latest = _latest;
    final keys = latest == null ? <String>[] : _differing(item, latest);
    return Scaffold(
      appBar: AppBar(title: const Text('내용 비교')),
      body: PageBody(
        onRefresh: _load,
        bottom: latest == null ? null : FilledButton(
          onPressed: () {
            ref.read(outboxProvider.notifier).resolveConflict(
              item.id, mine: item.isEdit ? _mine : {}, serverVersion: latest.version);
            Navigator.of(context).pop();
          },
          child: Text(item.isEdit ? '선택 적용' : '다시 보내기')),
        children: [
          if (_error != null) ErrorNote(_error!, onRetry: _load),
          if (_error == null && latest == null) const Padding(padding: EdgeInsets.all(32), child: Center(child: CircularProgressIndicator())),
          if (latest != null && !item.isEdit) const Panel(child: Text('다른 사람이 먼저 운행을 바꿨습니다. 최신 내용 위에 이 사진을 다시 보냅니다.', style: AppText.body)),
          if (latest != null && item.isEdit && keys.isEmpty) const EmptyState('다른 내용이 없습니다'),
          for (final key in keys) ...[
            Panel(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(tripFieldLabels[key] ?? key, style: AppText.subtitle),
              const SizedBox(height: 12),
              _Choice(
                title: '내 입력', value: _show(key, fieldValueText(item.fields[key], key), project: item.data['project'] as Json?),
                selected: _mine.contains(key), onTap: () => setState(() => _mine.add(key))),
              const SizedBox(height: 8),
              _Choice(
                title: '최신 값', value: _show(key, tripFieldText(latest!, item, key), project: latest.project == null ? null : {'code': latest.project!.code, 'name': latest.project!.name}),
                selected: !_mine.contains(key), onTap: () => setState(() => _mine.remove(key))),
            ])),
            const SizedBox(height: 12),
          ],
        ]));
  }
}

class _Choice extends StatelessWidget {
  const _Choice({required this.title, required this.value, required this.selected, required this.onTap});
  final String title, value;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Material(
    color: selected ? AppColors.blue100 : Colors.transparent,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(12), side: BorderSide(color: selected ? AppColors.brand : AppColors.blue200, width: selected ? 2 : 1)),
    child: InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Row(children: [
          Icon(selected ? Icons.radio_button_checked : Icons.radio_button_unchecked, color: selected ? AppColors.brand : AppColors.muted, size: 24),
          const SizedBox(width: 12),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(title, style: AppText.control),
            Text(value, style: AppText.label),
          ])),
        ]))));
}
