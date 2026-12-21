import 'dart:convert';

import 'package:bizdrive/core/api.dart';
import 'package:bizdrive/core/selected_vehicle.dart';
import 'package:bizdrive/core/session.dart';
import 'package:bizdrive/core/theme.dart';
import 'package:bizdrive/features/vehicle/vehicle_select_screen.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

class _FakeSessionController extends SessionController {
  bool cleared = false;

  @override
  Session? build() => Session(
        token: 'tok-test',
        expiresAt: DateTime.now().add(const Duration(hours: 1)),
        employeeId: 'emp-1',
        name: '가상갑',
        department: '영업팀',
      );

  @override
  Future<void> clear() async {
    cleared = true;
    state = null;
  }
}

class _FakeSelectedVehicle extends SelectedVehicle {
  @override
  String? build() => 'v-corp-1';

  @override
  Future<void> select(String id) async {
    state = id;
  }
}

void main() {
  testWidgets('법인/개인 탭 전환, 차량 선택, 개인차량 등록 후 즉시 선택', (tester) async {
    final vehicles = <Map<String, dynamic>>[
      {
        'id': 'v-corp-1',
        'kind': 'CORPORATE',
        'plate_no': '10가1001',
        'model': '카니발',
        'status': 'ACTIVE',
        'owner_id': null,
        'current_odo_km': 25086,
      },
      {
        'id': 'v-pers-1',
        'kind': 'PERSONAL',
        'plate_no': '20나2002',
        'model': '쏘나타',
        'status': 'ACTIVE',
        'owner_id': 'emp-1',
        'current_odo_km': 10000,
      },
    ];

    final mockHttp = MockClient((request) async {
      if (request.url.path == '/v1/vehicles' && request.method == 'GET') {
        return http.Response.bytes(
          utf8.encode(jsonEncode(vehicles)),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      if (request.url.path == '/v1/vehicles' && request.method == 'POST') {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        final created = {
          'id': 'v-pers-new',
          'kind': body['kind'],
          'plate_no': body['plate_no'],
          'model': body['model'],
          'status': 'ACTIVE',
          'owner_id': 'emp-1',
          'current_odo_km': null,
        };
        vehicles.add(created);
        return http.Response.bytes(
          utf8.encode(jsonEncode(created)),
          201,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('{}', 404);
    });

    final fakeSelected = _FakeSelectedVehicle();
    final router = GoRouter(
      initialLocation: '/vehicles',
      routes: [
        GoRoute(path: '/home', builder: (_, _) => const Scaffold(body: Text('HOME'))),
        GoRoute(path: '/vehicles', builder: (_, _) => const VehicleSelectScreen()),
      ],
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
          sessionProvider.overrideWith(_FakeSessionController.new),
          selectedVehicleProvider.overrideWith(() => fakeSelected),
        ],
        child: MaterialApp.router(theme: buildTheme(), routerConfig: router),
      ),
    );
    await tester.pumpAndSettle();

    // 법인 탭 표시
    expect(find.text('10가1001'), findsOneWidget);
    expect(find.text('20나2002'), findsNothing);
    expect(find.text('선택됨'), findsOneWidget);

    // 개인 탭 전환
    await tester.tap(find.text('개인'));
    await tester.pumpAndSettle();
    expect(find.text('10가1001'), findsNothing);
    expect(find.text('20나2002'), findsOneWidget);

    // 개인차량 등록 시트 열기
    await tester.tap(find.text('개인차량 등록'));
    await tester.pumpAndSettle();

    final fields = find.byType(TextField);
    await tester.enterText(fields.at(0), '30다3003');
    await tester.enterText(fields.at(1), '아반떼');
    await tester.tap(find.text('등록하고 선택'));
    await tester.pumpAndSettle();

    expect(fakeSelected.state, 'v-pers-new');
  });

  testWidgets('운행 중이거나 예약된 법인차량은 목록에 보이지만 고를 수 없고 사유가 보인다', (tester) async {
    Map<String, dynamic> corp(String id, String plate, Map<String, dynamic>? usage) => {
      'id': id, 'kind': 'CORPORATE', 'plate_no': plate, 'model': '카니발', 'status': 'ACTIVE', 'owner_id': null,
      'current_odo_km': 1000, 'usage': usage};
    final vehicles = [
      corp('v-free', '10가1001', null),
      corp('v-use', '10가1002', {'state': 'IN_USE', 'employee_name': '김운행', 'starts_at': '2026-12-19T09:30:00+09:00', 'ends_at': null}),
      corp('v-res', '10가1003', {'state': 'RESERVED', 'employee_name': '이예약', 'starts_at': '2026-12-19T10:00:00+09:00', 'ends_at': '2026-12-19T11:30:00+09:00'}),
    ];
    var fetches = 0;
    final mockHttp = MockClient((request) async {
      if (request.url.path == '/v1/vehicles') fetches++;
      return http.Response.bytes(utf8.encode(jsonEncode(vehicles)), 200, headers: {'content-type': 'application/json; charset=utf-8'});
    });
    final selected = _FakeSelectedVehicle();
    final router = GoRouter(initialLocation: '/vehicles', routes: [
      GoRoute(path: '/vehicles', builder: (_, _) => const VehicleSelectScreen()),
    ]);
    await tester.pumpWidget(ProviderScope(
      overrides: [
        apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
        sessionProvider.overrideWith(_FakeSessionController.new),
        selectedVehicleProvider.overrideWith(() => selected),
      ],
      child: MaterialApp.router(theme: buildTheme(), routerConfig: router)));
    await tester.pumpAndSettle();

    expect(fetches, greaterThanOrEqualTo(1));
    expect(find.text('10가1002'), findsOneWidget);
    expect(find.text('운행 중 · 김운행 · 09:30 출발'), findsOneWidget);
    expect(find.text('예약 · 이예약 · 10:00~11:30'), findsOneWidget);
    await tester.tap(find.text('10가1002'));
    await tester.tap(find.text('10가1003'));
    await tester.pumpAndSettle();
    expect(selected.state, 'v-corp-1');
    await tester.tap(find.text('10가1001'));
    await tester.pumpAndSettle();
    expect(selected.state, 'v-free');
  });

  testWidgets('사용자 변경 버튼 호출 시 세션 초기화', (tester) async {
    final mockHttp = MockClient((request) async {
      return http.Response.bytes(
        utf8.encode(jsonEncode([])),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
    });
    final fakeSession = _FakeSessionController();

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
          sessionProvider.overrideWith(() => fakeSession),
          selectedVehicleProvider.overrideWith(_FakeSelectedVehicle.new),
        ],
        child: MaterialApp(theme: buildTheme(), home: const VehicleSelectScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('등록된 법인차량이 없습니다'), findsOneWidget);
    await tester.tap(find.text('사용자 변경'));
    await tester.pumpAndSettle();

    expect(fakeSession.cleared, isTrue);
  });
}
