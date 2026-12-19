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
            {'id': 'emp-1', 'name': '김민수', 'department': '영업팀'},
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
    expect(find.text('김민수'), findsOneWidget);
    expect(find.text('박지연'), findsOneWidget);

    // 부서 검색
    await tester.enterText(find.byType(TextField), '개발');
    await tester.pumpAndSettle();

    expect(find.text('김민수'), findsNothing);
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
            {'id': 'emp-1', 'name': '김민수', 'department': '영업팀'},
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
}
