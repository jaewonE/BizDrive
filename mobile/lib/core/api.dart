import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

typedef Json = Map<String, dynamic>;

const apiUrl = String.fromEnvironment('API_URL', defaultValue: 'http://localhost:8000');

/// 입력한 서버 주소를 정리한다. 예: "192.168.0.10" -> "http://192.168.0.10:8000".
String normalizeServerUrl(String raw) {
  var value = raw.trim();
  if (value.isEmpty) return apiUrl;
  while (value.endsWith('/')) {
    value = value.substring(0, value.length - 1);
  }
  if (value.isEmpty) return apiUrl;
  final lower = value.toLowerCase();
  final hasScheme = lower.startsWith('http://') || lower.startsWith('https://');
  final candidate = hasScheme ? value : 'http://$value';
  final uri = Uri.tryParse(candidate);
  if (uri == null || !uri.hasAuthority || uri.host.isEmpty) return value;
  final normalized = (!hasScheme && !uri.hasPort) ? uri.replace(port: 8000) : uri;
  var result = normalized.toString();
  while (result.endsWith('/')) {
    result = result.substring(0, result.length - 1);
  }
  return result;
}

/// {url}/v1/health를 제한 시간 안에 확인한다.
Future<bool> checkServerHealth(String url, {Duration timeout = const Duration(seconds: 5), http.Client? client}) async {
  final own = client == null;
  final c = client ?? http.Client();
  try {
    final normalized = normalizeServerUrl(url);
    final response = await c.get(Uri.parse('$normalized/v1/health')).timeout(timeout);
    return response.statusCode >= 200 && response.statusCode < 300;
  } on Object {
    return false;
  } finally {
    if (own) c.close();
  }
}

/// 서버가 거절한 요청. message는 화면에 그대로 보여 준다.
class ApiException implements Exception {
  ApiException(this.status, this.body);
  final int status;
  final Json body;
  String get code => body['code'] as String? ?? 'UNKNOWN';
  bool get isVersionConflict => code == 'VERSION_CONFLICT';
  @override
  String toString() => body['message'] as String? ?? '요청을 처리하지 못했습니다';
}

/// 서버까지 가지 못한 요청. 나중에 같은 내용으로 다시 보내도 된다.
class OfflineException implements Exception {
  const OfflineException();
  @override
  String toString() => '연결이 없습니다. 다시 연결되면 자동으로 보냅니다';
}

class ApiClient {
  ApiClient({this.token, String? baseUrl, this.onUnauthorized, http.Client? client})
      : baseUrl = baseUrl == null ? apiUrl : normalizeServerUrl(baseUrl),
        _http = client ?? http.Client();
  final String? token;
  final String baseUrl;

  /// 토큰을 서버가 받지 않을 때(서버를 바꿨거나 만료) 부른다.
  final void Function()? onUnauthorized;
  final http.Client _http;

  Future<dynamic> get(String path, [Map<String, String?> query = const {}]) => _send('GET', path, query: query);
  Future<dynamic> post(String path, [Json body = const {}]) => _send('POST', path, body: body);
  Future<dynamic> put(String path, Json body) => _send('PUT', path, body: body);
  Future<dynamic> patch(String path, Json body) => _send('PATCH', path, body: body);
  Future<dynamic> delete(String path, [Map<String, String?> query = const {}]) => _send('DELETE', path, query: query);

  /// DB가 준비될 때까지(503) 60초 동안 같은 요청을 다시 보낸다.
  Future<dynamic> _send(String method, String path, {Map<String, String?> query = const {}, Json? body}) async {
    final params = {for (final e in query.entries) if (e.value != null) e.key: e.value!};
    final uri = Uri.parse('$baseUrl$path').replace(queryParameters: params.isEmpty ? null : params);
    final deadline = DateTime.now().add(const Duration(seconds: 60));
    while (true) {
      final request = http.Request(method, uri);
      if (token != null) request.headers['Authorization'] = 'Bearer $token';
      if (body != null) {
        request.headers['Content-Type'] = 'application/json';
        request.body = jsonEncode(body);
      }
      final response = await _guard(() async => http.Response.fromStream(await _http.send(request)));
      if (response.statusCode == 503 && DateTime.now().isBefore(deadline)) {
        await Future<void>.delayed(const Duration(seconds: 3));
        continue;
      }
      final decoded = response.bodyBytes.isEmpty ? null : jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode == 401 && token != null) onUnauthorized?.call();
      if (response.statusCode >= 400) throw ApiException(response.statusCode, decoded is Json ? decoded : {});
      return decoded;
    }
  }

  /// 원본을 올린다. 412는 이미 올라가 있다는 뜻이라 성공이다. 주소가 만료됐으면(403) ApiException을 던진다.
  Future<void> uploadOriginal(Json? target, List<int> bytes) async {
    if (target == null) return;
    final headers = (target['headers'] as Json).cast<String, String>();
    final response = await _guard(() => _http.put(Uri.parse(target['url'] as String), headers: headers, body: bytes), seconds: 60);
    if (response.statusCode >= 300 && response.statusCode != 412) {
      throw ApiException(response.statusCode, {'code': 'UPLOAD_FAILED', 'message': '사진을 올리지 못했습니다'});
    }
  }

  Future<http.Response> _guard(Future<http.Response> Function() call, {int seconds = 35}) async {
    try {
      return await call().timeout(Duration(seconds: seconds));
    } on SocketException {
      throw const OfflineException();
    } on TimeoutException {
      throw const OfflineException();
    } on http.ClientException {
      throw const OfflineException();
    }
  }
}
