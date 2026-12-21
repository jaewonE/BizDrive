import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/session.dart';
import '../../core/theme.dart';
import '../../core/widgets.dart';
import '../trip/outbox.dart';

class SettingsScreen extends ConsumerWidget {
  const SettingsScreen({super.key});

  Future<void> _logout(BuildContext context, WidgetRef ref) async {
    await ref.read(outboxProvider.notifier).ready;
    if (!context.mounted) return;
    final pending = ref.read(outboxProvider.notifier).hasPendingRecords;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('로그아웃할까요?'),
        content: pending
            ? const Text('아직 보내지 않은 기록이 있습니다. 기기에 보관되며 해당 사용자로 로그인하면 이어서 보낼 수 있습니다.')
            : null,
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('취소')),
          TextButton(onPressed: () => Navigator.pop(context, true), child: const Text('로그아웃')),
        ],
      ),
    );
    if (confirmed == true && context.mounted) {
      await ref.read(sessionProvider.notifier).clear();
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final session = ref.watch(sessionProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('설정')),
      body: PageBody(
        bottom: FilledButton(
          onPressed: () => _logout(context, ref),
          child: const Text('로그아웃'),
        ),
        children: [
          if (session != null)
            Panel(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('현재 사용자', style: AppText.label),
                  const SizedBox(height: 8),
                  Text(session.name, style: AppText.subtitle),
                  if (session.department.isNotEmpty)
                    Text(session.department, style: AppText.control),
                ],
              ),
            ),
        ],
      ),
    );
  }
}
