import 'dart:async';
import 'dart:convert';

import 'package:bizdrive/core/api.dart';
import 'package:bizdrive/core/session.dart';
import 'package:bizdrive/core/theme.dart';
import 'package:bizdrive/features/onboarding/user_select_screen.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _FakeSessionController extends SessionController {
  String? selectedEmployeeId;

  @override
  Session? build() => null;

  @override
  Future<void> select(String employeeId) async {
    selectedEmployeeId = employeeId;
    state = Session(
      token: 'tok-test',
      expiresAt: DateTime.now().add(const Duration(hours: 1)),
      employeeId: employeeId,
      name: '홍길동',
      department: '개발팀',
    );
  }
}

void main() {
  testWidgets('DB 연결 중 표시 후 사용자 검색 및 선택 동작', (tester) async {
    final healthCompleter = Completer<void>();
    var healthCalled = false;

    final mockHttp = MockClient((request) async {
      if (request.url.path == '/v1/health') {
        healthCalled = true;
        await healthCompleter.future;
        return http.Response(jsonEncode({'status': 'ok'}), 200);
      }
      if (request.url.path == '/v1/employees') {
        return http.Response.bytes(
          utf8.encode(jsonEncode([
            {'id': 'emp-1', 'name': '가상갑', 'department': '영업팀'},
            {'id': 'emp-2', 'name': '박지연', 'department': '개발팀'},
          ])),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('{}', 404);
    });

    final fakeSession = _FakeSessionController();

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
          sessionProvider.overrideWith(() => fakeSession),
        ],
        child: MaterialApp(theme: buildTheme(), home: const UserSelectScreen()),
      ),
    );

    expect(healthCalled, isTrue);
    expect(find.text('연결 중'), findsOneWidget);

    healthCompleter.complete();
    await tester.pumpAndSettle();

    expect(find.text('연결됨'), findsOneWidget);
    expect(find.text('가상갑'), findsOneWidget);
    expect(find.text('박지연'), findsOneWidget);

    // 부서 검색
    await tester.enterText(find.byType(TextField), '개발');
    await tester.pumpAndSettle();

    expect(find.text('가상갑'), findsNothing);
    expect(find.text('박지연'), findsOneWidget);

    // 선택 후 시작하기
    await tester.tap(find.text('박지연'));
    await tester.pumpAndSettle();
    expect(find.text('선택됨'), findsOneWidget);

    await tester.tap(find.text('시작하기'));
    await tester.pumpAndSettle();

    expect(fakeSession.selectedEmployeeId, 'emp-2');
  });

  testWidgets('검색 결과가 없을 때 빈 상태 표시', (tester) async {
    final mockHttp = MockClient((request) async {
      if (request.url.path == '/v1/health') {
        return http.Response(jsonEncode({'status': 'ok'}), 200);
      }
      if (request.url.path == '/v1/employees') {
        return http.Response.bytes(
          utf8.encode(jsonEncode([
            {'id': 'emp-1', 'name': '가상갑', 'department': '영업팀'},
          ])),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('{}', 404);
    });

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
          sessionProvider.overrideWith(_FakeSessionController.new),
        ],
        child: MaterialApp(theme: buildTheme(), home: const UserSelectScreen()),
      ),
    );
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField), '없는사람');
    await tester.pumpAndSettle();

    expect(find.text('일치하는 사용자가 없습니다'), findsOneWidget);
  });

  testWidgets('서버 오류 메시지를 그대로 표시', (tester) async {
    final mockHttp = MockClient((request) async {
      if (request.url.path == '/v1/health') {
        return http.Response(jsonEncode({'status': 'ok'}), 200);
      }
      return http.Response.bytes(
        utf8.encode(jsonEncode({'code': 'SERVER_ERROR', 'message': '사용자 목록 조회에 실패했습니다'})),
        500,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
    });

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
          sessionProvider.overrideWith(_FakeSessionController.new),
        ],
        child: MaterialApp(theme: buildTheme(), home: const UserSelectScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('사용자 목록 조회에 실패했습니다'), findsOneWidget);
    expect(find.text('다시 시도'), findsOneWidget);
  });

  testWidgets('직원이 120명이어도 ListView.builder로 스크롤 및 검색이 동작한다', (tester) async {
    final employees = [
      for (var i = 1; i <= 120; i++)
        {'id': 'emp-$i', 'name': '테스트직원$i', 'department': '부서${(i % 5) + 1}'},
    ];
    final mockHttp = MockClient((request) async {
      if (request.url.path == '/v1/health') {
        return http.Response(jsonEncode({'status': 'ok'}), 200);
      }
      if (request.url.path == '/v1/employees') {
        return http.Response.bytes(
          utf8.encode(jsonEncode(employees)),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('{}', 404);
    });

    final fakeSession = _FakeSessionController();

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
          sessionProvider.overrideWith(() => fakeSession),
        ],
        child: MaterialApp(theme: buildTheme(), home: const UserSelectScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byType(ListView), findsOneWidget);
    expect(find.text('테스트직원1'), findsOneWidget);
    // 120명 전체가 한꺼번에 빌드되지 않는다.
    expect(find.text('테스트직원120'), findsNothing);

    await tester.scrollUntilVisible(
      find.text('테스트직원120'),
      500,
      scrollable: find.descendant(of: find.byType(ListView), matching: find.byType(Scrollable)),
    );
    await tester.tap(find.text('테스트직원120'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('시작하기'));
    await tester.pumpAndSettle();
    expect(fakeSession.selectedEmployeeId, 'emp-120');
  });

  testWidgets('연결 실패 상태에서도 서버 주소를 바꾸고 저장할 수 있다', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    var healthOk = false;
    final checkedUrls = <String>[];
    var employeeCalls = 0;

    final mockHttp = MockClient((request) async {
      if (request.url.path == '/v1/health') {
        if (!healthOk) return http.Response('{}', 500);
        return http.Response(jsonEncode({'status': 'ok'}), 200);
      }
      if (request.url.path == '/v1/employees') {
        employeeCalls++;
        if (!healthOk) {
          return http.Response.bytes(
            utf8.encode(jsonEncode({'code': 'OFFLINE', 'message': '연결할 수 없습니다'})),
            500,
            headers: {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response.bytes(
          utf8.encode(jsonEncode([
            {'id': 'emp-1', 'name': '홍길동', 'department': '개발팀'},
          ])),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('{}', 404);
    });

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          preferencesProvider.overrideWithValue(prefs),
          apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
          sessionProvider.overrideWith(_FakeSessionController.new),
          healthCheckerProvider.overrideWithValue((url) async {
            checkedUrls.add(url);
            return healthOk;
          }),
        ],
        child: MaterialApp(theme: buildTheme(), home: const UserSelectScreen()),
      ),
    );
    await tester.pumpAndSettle();

    // 연결 실패 중에도 서버 주소 버튼이 보인다.
    expect(find.text('서버 주소'), findsOneWidget);
    final beforeCalls = employeeCalls;

    await tester.tap(find.text('서버 주소'));
    await tester.pumpAndSettle();

    final dialogField = find.descendant(of: find.byType(AlertDialog), matching: find.byType(TextField));
    await tester.enterText(dialogField, '192.168.0.10');
    await tester.tap(find.text('저장'));
    await tester.pumpAndSettle();

    expect(checkedUrls, ['http://192.168.0.10:8000']);
    expect(find.text('연결하지 못했습니다'), findsOneWidget);
    expect(find.text('그래도 저장'), findsOneWidget);

    // 실패해도 저장할 수 있고 저장 후 직원 목록을 다시 불러온다.
    await tester.tap(find.text('그래도 저장'));
    await tester.pumpAndSettle();
    expect(prefs.getString('server_url'), 'http://192.168.0.10:8000');
    expect(employeeCalls, greaterThan(beforeCalls));

    // 다시 열어서 연결 성공 시 즉시 저장, 기본값 되돌리기 확인
    healthOk = true;
    await tester.tap(find.text('서버 주소'));
    await tester.pumpAndSettle();
    expect(find.text('http://192.168.0.10:8000'), findsOneWidget);

    await tester.tap(find.text('기본값으로 되돌리기'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('저장'));
    await tester.pumpAndSettle();

    expect(prefs.getString('server_url'), isNull);
    expect(find.text('홍길동'), findsOneWidget);
  });
}
