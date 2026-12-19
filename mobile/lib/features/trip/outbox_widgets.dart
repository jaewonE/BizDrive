import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/theme.dart';
import '../../core/widgets.dart';
import 'conflict_screen.dart';
import 'outbox.dart';

String outboxLabel(OutboxItem item) => switch (item.kind) {
  OutboxKind.start => '출발 사진',
  OutboxKind.finish => '도착 사진',
  OutboxKind.replace => item.phase == 'ARRIVAL' ? '도착 사진 다시 찍기' : '출발 사진 다시 찍기',
  OutboxKind.update => '운행 정보',
  OutboxKind.expense => '경비',
  OutboxKind.refuel => '주유 영수증',
};

/// 보내지 못한 항목. 거절 이유를 그대로 보여 주고 지우거나 다시 보낼 수 있다.
class OutboxProblemTile extends ConsumerWidget {
  const OutboxProblemTile(this.item, {super.key});
  final OutboxItem item;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final conflict = item.status == OutboxStatus.conflict;
    final outbox = ref.read(outboxProvider.notifier);
    return Panel(
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          StatusBadge(conflict ? '비교 필요' : '전송 실패', tone: conflict ? Tone.warning : Tone.danger),
          Text(outboxLabel(item), style: AppText.subtitle),
        ]),
        const SizedBox(height: 8),
        Text(item.error ?? '보내지 못했습니다', style: AppText.body),
        const SizedBox(height: 16),
        if (conflict)
          SecondaryButton(
            label: '비교하기',
            onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => OutboxConflictScreen(itemId: item.id)))),
        if (!conflict) SecondaryButton(label: '다시 보내기', onPressed: () => outbox.retry(item.id)),
        const SizedBox(height: 8),
        TextButton(onPressed: () => outbox.discard(item.id), child: const Text('삭제')),
      ]));
  }
}
