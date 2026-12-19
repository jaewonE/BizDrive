import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api.dart';
import '../../core/models.dart';
import '../../core/session.dart';
import '../../core/theme.dart';
import '../../core/widgets.dart';

final healthWakeProvider = FutureProvider.autoDispose<bool>((ref) async {
  await ref.watch(apiProvider).get('/v1/health');
  return true;
});

final employeesProvider = FutureProvider.autoDispose<List<Employee>>((ref) async {
  final rows = await ref.watch(apiProvider).get('/v1/employees') as List;
  return [for (final row in rows) Employee.fromJson(row as Json)];
});

class UserSelectScreen extends ConsumerStatefulWidget {
  const UserSelectScreen({super.key});

  @override
  ConsumerState<UserSelectScreen> createState() => _UserSelectScreenState();
}

class _UserSelectScreenState extends ConsumerState<UserSelectScreen> {
  final _searchController = TextEditingController();
  String _query = '';
  String? _selectedId;
  bool _submitting = false;
  Object? _submitError;

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final employeeId = _selectedId;
    if (employeeId == null || _submitting) return;
    setState(() {
      _submitting = true;
      _submitError = null;
    });
    try {
      await ref.read(sessionProvider.notifier).select(employeeId);
    } catch (e) {
      if (mounted) {
        setState(() => _submitError = e);
      }
    } finally {
      if (mounted) {
        setState(() => _submitting = false);
      }
    }
  }

  Future<void> _refresh() async {
    ref.invalidate(healthWakeProvider);
    ref.invalidate(employeesProvider);
    await ref.read(employeesProvider.future).catchError((_) => <Employee>[]);
  }

  List<Employee> _filter(List<Employee> employees) {
    final q = _query.trim().toLowerCase();
    if (q.isEmpty) return employees;
    return [
      for (final e in employees)
        if (e.name.toLowerCase().contains(q) || e.department.toLowerCase().contains(q)) e,
    ];
  }

  @override
  Widget build(BuildContext context) {
    final health = ref.watch(healthWakeProvider);
    final employees = ref.watch(employeesProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('사용자 선택')),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: contentMaxWidth),
            child: Column(
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(pagePadding, pagePadding, pagePadding, 12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      _ConnectionBanner(health: health, onRetry: () => ref.invalidate(healthWakeProvider)),
                      const SizedBox(height: 16),
                      Labeled(
                        label: '이름 · 부서 검색',
                        child: TextField(
                          controller: _searchController,
                          textInputAction: TextInputAction.search,
                          decoration: InputDecoration(
                            hintText: '이름 또는 부서 입력',
                            prefixIcon: const Icon(Icons.search, color: AppColors.muted),
                            suffixIcon: _query.isEmpty
                                ? null
                                : IconButton(
                                    tooltip: '검색어 지우기',
                                    icon: const Icon(Icons.close, color: AppColors.muted),
                                    onPressed: () {
                                      _searchController.clear();
                                      setState(() => _query = '');
                                    },
                                  ),
                          ),
                          onChanged: (value) => setState(() => _query = value),
                        ),
                      ),
                    ],
                  ),
                ),
                Expanded(
                  child: RefreshIndicator(
                    onRefresh: _refresh,
                    child: employees.when(
                      loading: () => ListView(
                        physics: const AlwaysScrollableScrollPhysics(),
                        padding: const EdgeInsets.symmetric(horizontal: pagePadding, vertical: 40),
                        children: const [
                          Center(
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                CircularProgressIndicator(),
                                SizedBox(height: 12),
                                Text('사용자 목록을 불러오는 중', style: AppText.control),
                              ],
                            ),
                          ),
                        ],
                      ),
                      error: (err, _) => ListView(
                        physics: const AlwaysScrollableScrollPhysics(),
                        padding: const EdgeInsets.all(pagePadding),
                        children: [ErrorNote(err, onRetry: () => ref.invalidate(employeesProvider))],
                      ),
                      data: (list) {
                        final filtered = _filter(list);
                        if (list.isEmpty) {
                          return ListView(
                            physics: const AlwaysScrollableScrollPhysics(),
                            padding: const EdgeInsets.symmetric(horizontal: pagePadding),
                            children: const [EmptyState('등록된 사용자가 없습니다')],
                          );
                        }
                        if (filtered.isEmpty) {
                          return ListView(
                            physics: const AlwaysScrollableScrollPhysics(),
                            padding: const EdgeInsets.symmetric(horizontal: pagePadding),
                            children: const [EmptyState('일치하는 사용자가 없습니다')],
                          );
                        }
                        return ListView.builder(
                          physics: const AlwaysScrollableScrollPhysics(),
                          padding: const EdgeInsets.fromLTRB(pagePadding, 4, pagePadding, 16),
                          itemCount: filtered.length,
                          itemBuilder: (context, index) {
                            final employee = filtered[index];
                            return Padding(
                              padding: const EdgeInsets.only(bottom: 10),
                              child: _EmployeeTile(
                                employee: employee,
                                selected: employee.id == _selectedId,
                                onTap: _submitting ? null : () => setState(() => _selectedId = employee.id),
                              ),
                            );
                          },
                        );
                      },
                    ),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(pagePadding, 8, pagePadding, 16),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (_submitError != null) ...[
                        ErrorNote(_submitError!),
                        const SizedBox(height: 12),
                      ],
                      FilledButton(
                        onPressed: _selectedId == null || _submitting ? null : _submit,
                        child: Text(_submitting ? '연결 중...' : '시작하기'),
                      ),
                    ],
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

class _ConnectionBanner extends StatelessWidget {
  const _ConnectionBanner({required this.health, required this.onRetry});
  final AsyncValue<bool> health;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) => health.when(
        loading: () => const Row(
          children: [
            SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
            SizedBox(width: 10),
            Expanded(child: StatusBadge('연결 중', tone: Tone.info)),
          ],
        ),
        error: (err, _) => ErrorNote(err, onRetry: onRetry),
        data: (_) => const Row(
          children: [
            StatusBadge('연결됨', tone: Tone.success),
          ],
        ),
      );
}

class _EmployeeTile extends StatelessWidget {
  const _EmployeeTile({required this.employee, required this.selected, required this.onTap});
  final Employee employee;
  final bool selected;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Material(
        color: selected ? AppColors.blue100 : AppColors.soft,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(18),
          side: BorderSide(color: selected ? AppColors.brand : AppColors.blue200, width: selected ? 1.5 : 1),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 16),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(employee.name, style: AppText.subtitle),
                      const SizedBox(height: 2),
                      Text(employee.department, style: AppText.control),
                    ],
                  ),
                ),
                if (selected) const StatusBadge('선택됨', tone: Tone.info),
              ],
            ),
          ),
        ),
      );
}
