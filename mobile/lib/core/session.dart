import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';

class Session {
  const Session({required this.token, required this.expiresAt, required this.employeeId, required this.name, required this.department});
  factory Session.fromJson(Json json) {
    final employee = json['employee'] as Json;
    return Session(
      token: json['token'] as String, expiresAt: DateTime.parse(json['expires_at'] as String),
      employeeId: employee['id'] as String, name: employee['name'] as String, department: employee['department'] as String);
  }
  final String token, employeeId, name, department;
  final DateTime expiresAt;
}

/// main()에서 실제 값으로 바꿔 넣는다.
final preferencesProvider = Provider<SharedPreferences>((_) => throw UnimplementedError());

class SessionController extends Notifier<Session?> {
  static const _key = 'session';

  @override
  Session? build() {
    final raw = ref.read(preferencesProvider).getString(_key);
    return raw == null ? null : Session.fromJson(jsonDecode(raw) as Json);
  }

  /// 모바일은 직원 역할만 쓴다.
  Future<void> select(String employeeId) async {
    final json = await ApiClient().post('/v1/session', {'role': 'EMPLOYEE', 'employee_id': employeeId}) as Json;
    await ref.read(preferencesProvider).setString(_key, jsonEncode(json));
    state = Session.fromJson(json);
  }

  Future<void> clear() async {
    await ref.read(preferencesProvider).remove(_key);
    state = null;
  }

  /// 토큰이 만료됐으면 같은 직원으로 다시 받는다. 밀린 운행을 보낼 때 세션이 끊기지 않게 한다.
  Future<void> renewIfExpired() async {
    final current = state;
    if (current != null && current.expiresAt.isBefore(DateTime.now().add(const Duration(minutes: 5)))) await select(current.employeeId);
  }
}

final sessionProvider = NotifierProvider<SessionController, Session?>(SessionController.new);
final apiProvider = Provider<ApiClient>((ref) => ApiClient(token: ref.watch(sessionProvider)?.token));
