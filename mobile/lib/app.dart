import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import 'core/selected_vehicle.dart';
import 'core/session.dart';
import 'core/theme.dart';
import 'features/onboarding/user_select_screen.dart';
import 'features/records/records_screen.dart';
import 'features/reservation/reservation_screen.dart';
import 'features/settings/settings_screen.dart';
import 'features/trip/outbox.dart';
import 'features/trip/trip_detail_screen.dart';
import 'features/trip/trip_support.dart';
import 'features/trip/trip_home_screen.dart';
import 'features/vehicle/vehicle_select_screen.dart';

final routerProvider = Provider<GoRouter>((ref) {
  final refresh = ValueNotifier(0);
  ref.listen(sessionProvider, (_, _) => refresh.value++);
  ref.onDispose(refresh.dispose);
  return GoRouter(
    initialLocation: '/trip',
    refreshListenable: refresh,
    redirect: (_, state) {
      final signedIn = ref.read(sessionProvider) != null;
      if (!signedIn) return '/user';
      return state.matchedLocation == '/user' ? '/trip' : null;
    },
    routes: [
      GoRoute(path: '/user', builder: (_, _) => const UserSelectScreen()),
      GoRoute(path: '/vehicles', builder: (_, _) => const VehicleSelectScreen()),
      GoRoute(path: '/trips/:id', builder: (_, state) => TripDetailScreen(tripId: state.pathParameters['id']!)),
      StatefulShellRoute.indexedStack(
        builder: (_, _, shell) => _Tabs(shell),
        branches: [
          StatefulShellBranch(routes: [GoRoute(path: '/trip', builder: (_, _) => const TripHomeScreen())]),
          StatefulShellBranch(routes: [GoRoute(path: '/reservation', builder: (_, _) => const ReservationScreen())]),
          StatefulShellBranch(routes: [GoRoute(path: '/records', builder: (_, _) => const RecordsScreen())]),
          StatefulShellBranch(routes: [GoRoute(path: '/settings', builder: (_, _) => const SettingsScreen())]),
        ]),
    ]);
});

class _Tabs extends ConsumerStatefulWidget {
  const _Tabs(this.shell);
  final StatefulNavigationShell shell;

  @override
  ConsumerState<_Tabs> createState() => _TabsState();
}

class _TabsState extends ConsumerState<_Tabs> {
  bool _showing = false;

  /// 운행 시작이 거절됐다. 선택을 풀고 안내한 뒤 처음 화면으로 돌아간다. 쌓인 거절은 하나씩 보여 준다.
  Future<void> _showRefusals() async {
    if (_showing) return;
    _showing = true;
    try {
      StartRefusal? refusal;
      while (mounted && (refusal = ref.read(startRefusalsProvider.notifier).take()) != null) {
        await ref.read(selectedVehicleProvider.notifier).clear();
        ref.read(manualVehicleProvider.notifier).clear();
        unawaited(ref.read(movingTripsProvider.notifier).unmarkMoving(refusal!.tripId));
        ref.invalidate(vehiclesProvider);
        ref.invalidate(tripListProvider);
        if (!mounted) return;
        // 열려 있던 운행 화면이 안내를 덮지 않도록 처음 화면으로 먼저 돌아온 뒤 띄운다
        GoRouter.of(context).go('/trip');
        await WidgetsBinding.instance.endOfFrame;
        if (!mounted) return;
        await showDialog<void>(
          context: context,
          builder: (ctx) => AlertDialog(
            title: Text(refusal!.title),
            content: Text(refusal.message),
            actions: [TextButton(onPressed: () => Navigator.of(ctx).pop(), child: const Text('확인'))],
          ),
        );
      }
    } finally {
      _showing = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(startRefusalsProvider, (_, next) {
      if (next.isNotEmpty) unawaited(_showRefusals());
    });
    return _scaffold(context);
  }

  Widget _scaffold(BuildContext context) {
    final shell = widget.shell;
    return Scaffold(
    body: shell,
    bottomNavigationBar: NavigationBar(
      selectedIndex: shell.currentIndex,
      onDestinationSelected: (i) => shell.goBranch(i, initialLocation: i == shell.currentIndex),
      destinations: const [
        NavigationDestination(icon: Icon(Icons.directions_car_outlined), label: '운행'),
        NavigationDestination(icon: Icon(Icons.event_outlined), label: '예약'),
        NavigationDestination(icon: Icon(Icons.list_alt_outlined), label: '기록'),
        NavigationDestination(icon: Icon(Icons.settings_outlined), label: '설정'),
      ]));
  }
}

class BizDriveApp extends ConsumerWidget {
  const BizDriveApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) => MaterialApp.router(
    title: 'BizDrive', theme: buildTheme(), debugShowCheckedModeBanner: false, routerConfig: ref.watch(routerProvider));
}
