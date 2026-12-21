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

/// 서버 주소. 저장된 값이 없으면 빌드 시 API_URL 기본값을 쓴다.
class ServerUrlController extends Notifier<String> {
  static const _key = 'server_url';

  @override
  String build() {
    final raw = ref.read(preferencesProvider).getString(_key);
    return (raw == null || raw.trim().isEmpty) ? apiUrl : normalizeServerUrl(raw);
  }

  Future<String> save(String input) async {
    final normalized = normalizeServerUrl(input);
    if (normalized == apiUrl) {
      await ref.read(preferencesProvider).remove(_key);
    } else {
      await ref.read(preferencesProvider).setString(_key, normalized);
    }
    state = normalized;
    return normalized;
  }

  Future<void> reset() async {
    await ref.read(preferencesProvider).remove(_key);
    state = apiUrl;
  }
}

final serverUrlProvider = NotifierProvider<ServerUrlController, String>(ServerUrlController.new);

final healthCheckerProvider = Provider<Future<bool> Function(String url)>((_) => checkServerHealth);

final loginApiProvider = Provider<ApiClient>(
  (ref) => ApiClient(baseUrl: ref.watch(serverUrlProvider)),
);

class SessionController extends Notifier<Session?> {
  static const _key = 'session';

  @override
  Session? build() {
    final raw = ref.read(preferencesProvider).getString(_key);
    return raw == null ? null : Session.fromJson(jsonDecode(raw) as Json);
  }

  /// 모바일은 직원 역할만 쓴다.
  Future<void> select(String employeeId) async {
    final json = await ref.read(loginApiProvider).post('/v1/session', {'role': 'EMPLOYEE', 'employee_id': employeeId}) as Json;
    await ref.read(preferencesProvider).setString(_key, jsonEncode(json));
    state = Session.fromJson(json);
  }

  Future<void> clear() async {
    final prefs = ref.read(preferencesProvider);
    await prefs.remove('vehicle_id');
    await prefs.remove('trip_pick_intent');
    await prefs.remove(_key);
    state = null;
  }

  /// 토큰이 만료됐으면 같은 직원으로 다시 받는다. 밀린 운행을 보낼 때 세션이 끊기지 않게 한다.
  Future<void> renewIfExpired() async {
    final current = state;
    if (current == null || !current.expiresAt.isBefore(DateTime.now().add(const Duration(minutes: 5)))) return;
    final json = await ref.read(loginApiProvider).post('/v1/session', {
      'role': 'EMPLOYEE', 'employee_id': current.employeeId,
    }) as Json;
    if (state != current) return;
    await ref.read(preferencesProvider).setString(_key, jsonEncode(json));
    if (state == current) state = Session.fromJson(json);
  }
}

final sessionProvider = NotifierProvider<SessionController, Session?>(SessionController.new);
final apiProvider = Provider<ApiClient>(
  (ref) {
    final session = ref.watch(sessionProvider);
    return ApiClient(
      baseUrl: ref.watch(serverUrlProvider),
      token: session?.token,
      onUnauthorized: () {
        if (ref.mounted && ref.read(sessionProvider) == session) {
          ref.read(sessionProvider.notifier).clear();
        }
      },
    );
  },
);
