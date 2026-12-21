import 'dart:convert';

import 'package:bizdrive/core/api.dart';
import 'package:bizdrive/core/session.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  test('실제 API provider에서 사용자 선택과 로그아웃 후 재선택이 동작한다', () async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final client = MockClient((request) async {
      expect(request.method, 'POST');
      expect(request.url.path, '/v1/session');
      final body = jsonDecode(request.body) as Json;
      final id = body['employee_id'] as String;
      expect(body['role'], 'EMPLOYEE');
      return http.Response(jsonEncode({
        'token': 'test-token-$id',
        'expires_at': '2099-01-01T00:00:00Z',
        'employee': {'id': id, 'name': '직원', 'department': '시험'},
      }), 200, headers: {'content-type': 'application/json; charset=utf-8'});
    });
    final container = ProviderContainer(overrides: [
      preferencesProvider.overrideWithValue(prefs),
      loginApiProvider.overrideWithValue(ApiClient(client: client)),
    ]);
    addTearDown(container.dispose);
    addTearDown(client.close);
    final subscription = container.listen(apiProvider, (_, _) {});
    addTearDown(subscription.close);

    final session = container.read(sessionProvider.notifier);
    expect(container.read(apiProvider).token, isNull);
    await session.select('first');
    expect(container.read(apiProvider).token, 'test-token-first');
    expect(prefs.getString('session'), isNotNull);

    await session.clear();
    expect(container.read(apiProvider).token, isNull);
    expect(prefs.getString('session'), isNull);

    await session.select('second');
    expect(container.read(sessionProvider)?.employeeId, 'second');
    expect(container.read(apiProvider).token, 'test-token-second');
  });
}
