import 'dart:convert';
import 'dart:io';

import 'package:bizdrive/core/api.dart';
import 'package:bizdrive/core/session.dart';
import 'package:bizdrive/features/trip/outbox.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

const vehicleJson = {'id': 'v-1', 'kind': 'CORPORATE', 'plate_no': '00가1001', 'model': '카니발', 'current_odo_km': 25000};
const personalVehicleJson = {'id': 'v-2', 'kind': 'PERSONAL', 'plate_no': '12나3456', 'model': '아반떼', 'current_odo_km': 1000};

Map<String, dynamic> sessionJson() => {
  'token': 'tok', 'expires_at': DateTime.now().add(const Duration(hours: 8)).toUtc().toIso8601String(), 'role': 'EMPLOYEE',
  'employee': {'id': 'e-1', 'name': '시험 사용자', 'department': '시험팀'}};

/// 서버처럼 version을 올리고, 같은 사진 재전송은 같은 결과를 주는 가짜 서버.
class FakeBackend {
  final trips = <String, Map<String, dynamic>>{};
  final calls = <String>[];
  final puts = <String>[];
  final bodies = <String, List<Map<String, dynamic>>>{};
  bool offline = false;
  bool dropNextResponse = false;
  int expiredPuts = 0;
  Map<String, dynamic>? rejectStart;
  int rejectStartStatus = 422;
  Map<String, dynamic>? listError;
  Map<String, dynamic>? expenseCategoriesError;
  List<Map<String, dynamic>> projects = [{'id': 'p-1', 'code': 'P-001', 'name': '시험 프로젝트', 'completed': false}];
  List<Map<String, dynamic>> expenseCategories = [
    {'account': '여비교통비', 'sub_accounts': ['시내교통비', '출장비']},
    {'account': '소모품비', 'sub_accounts': <String>[]},
  ];
  final projectQueries = <String?>[];
  Map<String, dynamic>? vehicle;
  List<dynamic> reservations = [];
  List<dynamic> tripList = [];
  late final http.Client client = MockClient(_handle);

  ApiClient get api => ApiClient(token: 'tok', client: client);

  Map<String, dynamic> seedTrip(String id, {int version = 1, Map<String, dynamic>? vehicle, String status = 'IN_PROGRESS'}) {
    final trip = {
      'id': id, 'vehicle': vehicle ?? vehicleJson, 'status': status, 'origin': null, 'destination': null, 'waypoints': <String>[],
      'project': null, 'document_no': null, 'started_at': '2026-12-19T09:00:00+09:00', 'ended_at': null, 'departure_odo_km': null,
      'arrival_odo_km': null, 'distance_km': null, 'review_status': 'UNCONFIRMED', 'pending_upload_phases': <String>[],
      'missing_fields': <String>[], 'issues': <Map<String, dynamic>>[], 'expense': null, 'photos': <Map<String, dynamic>>[],
      'refuels': <Map<String, dynamic>>[], 'version': version, '_uploaded': <String>{},
    };
    trips[id] = trip;
    return trip;
  }

  Map<String, dynamic> view(Map<String, dynamic> t) => {for (final e in t.entries) if (!e.key.startsWith('_')) e.key: e.value};

  Map<String, dynamic> addPhoto(
    Map<String, dynamic> trip,
    String phase,
    Map<String, dynamic> req, {
    String status = 'QUEUED',
    int? km,
    String? url,
    String? cropUrl,
  }) {
    final photos = trip['photos'] as List;
    for (final p in photos) {
      if ((p as Map)['phase'] == phase) p['is_current'] = false;
    }
    final photo = {
      'id': req['id'], 'phase': phase, 'is_current': true, 'analysis_status': status, 'check_reason': null, 'ai_value_km': km,
      'suggested_km': km, 'ai_engine': null, 'captured_at': null, 'uploaded_at': null, 'url': url, 'crop_url': cropUrl};
    photos.add(photo);
    return photo;
  }

  Map<String, dynamic> _upload(String photoId, Map<String, dynamic> trip) => (trip['_uploaded'] as Set).contains(photoId)
      ? {}
      : {'url': 'https://s3.test/up/$photoId', 'headers': {'x-amz-checksum': 'x'}, 'expires_at': '2026-12-19T10:00:00+09:00'};

  Future<http.Response> _handle(http.Request r) async {
    if (r.url.host == 's3.test') {
      final id = r.url.pathSegments.last;
      if (offline) throw const SocketException('offline');
      puts.add(id);
      if (expiredPuts > 0) {
        expiredPuts--;
        return http.Response('expired', 403);
      }
      for (final t in trips.values) {
        final uploaded = t['_uploaded'] as Set;
        if (uploaded.contains(id)) return http.Response('', 412);
        if ((t['photos'] as List).any((p) => (p as Map)['id'] == id)) {
          uploaded.add(id);
          return http.Response('', 200);
        }
      }
      return http.Response('', 200);
    }
    if (offline) throw const SocketException('offline');
    final key = '${r.method} ${r.url.path}';
    calls.add(key);
    final body = r.body.isEmpty ? null : jsonDecode(r.body) as Map<String, dynamic>;
    if (body != null) bodies.putIfAbsent(key, () => []).add(body);
    final response = _route(r, body);
    final mutating = r.method != 'GET';
    if (dropNextResponse && mutating && response.statusCode < 300) {
      dropNextResponse = false;
      throw const SocketException('lost response');
    }
    return response;
  }

  http.Response _json(int status, Object body) =>
      http.Response.bytes(utf8.encode(jsonEncode(body)), status, headers: {'content-type': 'application/json; charset=utf-8'});

  http.Response _error(int status, String code, String message) => _json(status, {'code': code, 'message': message});

  http.Response _route(http.Request r, Map<String, dynamic>? body) {
    final path = r.url.path;
    final parts = r.url.pathSegments;
    const otherEmployee = {'id': 'e-2', 'name': '가상 사용자', 'department': '가상팀'};
    if (r.method == 'GET' && path == '/v1/health') return _json(200, {});
    if (r.method == 'GET' && path == '/v1/employees') {
      return _json(200, [sessionJson()['employee'], otherEmployee]);
    }
    if (r.method == 'POST' && path == '/v1/session' && body?['employee_id'] == otherEmployee['id']) {
      return _json(201, {...sessionJson(), 'employee': otherEmployee});
    }
    if (r.method == 'GET' && path == '/v1/vehicles') return _json(200, [vehicle ?? vehicleJson, personalVehicleJson]);
    if (r.method == 'GET' && path == '/v1/reservations') return _json(200, reservations);
    if (r.method == 'GET' && path == '/v1/projects') {
      final q = r.url.queryParameters['q'];
      projectQueries.add(q);
      if (q == null || q.length < 2) return _json(200, projects);
      final lower = q.toLowerCase();
      return _json(200, [
        for (final p in projects)
          if ((p['code'] as String).toLowerCase().contains(lower) || (p['name'] as String).toLowerCase().contains(lower)) p,
      ]);
    }
    if (r.method == 'GET' && path == '/v1/expense-categories') {
      if (expenseCategoriesError != null) return _json(500, expenseCategoriesError!);
      return _json(200, expenseCategories);
    }
    if (r.method == 'GET' && path == '/v1/trips') {
      if (listError != null) return _json(400, listError!);
      return _json(200, {'items': tripList.isNotEmpty ? tripList : [for (final t in trips.values) view(t)], 'total': trips.length});
    }
    if (r.method == 'POST' && path == '/v1/trips') {
      if (rejectStart != null) return _json(rejectStartStatus, rejectStart!);
      final id = body!['id'] as String;
      final existing = trips[id];
      if (existing != null) return _json(200, {'trip': view(existing), 'upload': _upload(body['photo']['id'] as String, existing).isEmpty ? null : _upload(body['photo']['id'] as String, existing)});
      final trip = seedTrip(id, vehicle: (vehicle ?? vehicleJson));
      addPhoto(trip, 'DEPARTURE', body['photo'] as Map<String, dynamic>);
      return _json(201, {'trip': view(trip), 'upload': _upload(body['photo']['id'] as String, trip)});
    }
    if (r.method == 'PATCH' && parts.length == 3 && parts[1] == 'refuels') {
      for (final t in trips.values) {
        for (final refuel in (t['refuels'] as List).cast<Map<String, dynamic>>()) {
          if (refuel['id'] != parts[2]) continue;
          if (body!['version'] != t['version']) return _error(409, 'VERSION_CONFLICT', '다른 사람이 먼저 바꿨습니다');
          refuel
            ..['liters'] = body['liters']
            ..['amount'] = body['amount']
            ..['card_type'] = body['card_type'];
          t['version'] = (t['version'] as int) + 1;
          refuel['trip_version'] = t['version'];
          return _json(200, refuel);
        }
      }
    }
    if (parts.length >= 3 && parts[0] == 'v1' && parts[1] == 'trips') {
      final trip = trips[parts[2]];
      if (trip == null) return _error(404, 'NOT_FOUND', '운행을 찾을 수 없습니다');
      final sub = parts.length > 3 ? parts[3] : null;
      if (r.method == 'GET' && sub == null) return _json(200, view(trip));
      if (r.method == 'PATCH' && sub == null) {
        if (body!['version'] != trip['version']) return _error(409, 'VERSION_CONFLICT', '다른 사람이 먼저 바꿨습니다');
        for (final e in body.entries) {
          if (e.key != 'version') trip[e.key] = e.value;
        }
        trip['version'] = (trip['version'] as int) + 1;
        return _json(200, view(trip));
      }
      if (r.method == 'PATCH' && sub == 'expense') {
        if (body!['version'] != trip['version']) return _error(409, 'VERSION_CONFLICT', '다른 사람이 먼저 바꿨습니다');
        trip['expense'] = {...?(trip['expense'] as Map<String, dynamic>?), ...body}..remove('version');
        trip['version'] = (trip['version'] as int) + 1;
        return _json(200, view(trip));
      }
      if (r.method == 'PUT' && sub == 'photos' && parts.length == 5) {
        final phase = parts[4];
        final photo = body!['photo'] as Map<String, dynamic>;
        final known = (trip['photos'] as List).any((p) => (p as Map)['id'] == photo['id']);
        if (known) return _json(200, {'trip': view(trip), 'upload': _upload(photo['id'] as String, trip).isEmpty ? null : _upload(photo['id'] as String, trip)});
        if (body['version'] != trip['version']) return _error(409, 'VERSION_CONFLICT', '다른 사람이 먼저 바꿨습니다');
        addPhoto(trip, phase, photo);
        trip['version'] = (trip['version'] as int) + 1;
        return _json(200, {'trip': view(trip), 'upload': _upload(photo['id'] as String, trip)});
      }
      if (r.method == 'POST' && sub == 'arrival') {
        final photo = body!['photo'] as Map<String, dynamic>;
        final known = (trip['photos'] as List).any((p) => (p as Map)['id'] == photo['id']);
        if (known) return _json(200, {'trip': view(trip), 'upload': _upload(photo['id'] as String, trip).isEmpty ? null : _upload(photo['id'] as String, trip)});
        if (body['version'] != trip['version']) return _error(409, 'VERSION_CONFLICT', '다른 사람이 먼저 바꿨습니다');
        addPhoto(trip, 'ARRIVAL', photo);
        trip['status'] = 'COMPLETED';
        trip['ended_at'] = body['ended_at'];
        trip['version'] = (trip['version'] as int) + 1;
        return _json(200, {'trip': view(trip), 'upload': _upload(photo['id'] as String, trip)});
      }
      if (r.method == 'POST' && sub == 'refuels') {
        final id = body!['id'] as String;
        final refuels = trip['refuels'] as List;
        var refuel = refuels.cast<Map<String, dynamic>>().where((x) => x['id'] == id).firstOrNull;
        if (refuel == null) {
          if (body['version'] != trip['version']) return _error(409, 'VERSION_CONFLICT', '다른 사람이 먼저 바꿨습니다');
          refuel = {
            'id': id, 'trip_id': trip['id'], 'trip_version': (trip['version'] as int) + 1, 'liters': null, 'amount': null, 'card_type': null,
            'analysis_status': 'QUEUED', 'check_reason': null, 'ai_liters': null, 'ai_amount': null, 'suggested_card_type': null, 'receipt_url': null};
          refuels.add(refuel);
          trip['version'] = (trip['version'] as int) + 1;
        }
        return _json(refuel['id'] == id && (trip['_uploaded'] as Set).contains(id) ? 200 : 201, {
          'refuel': refuel, 'upload': _upload(id, trip).isEmpty ? null : _upload(id, trip)});
      }
    }
    return _error(404, 'NOT_FOUND', '없는 경로입니다: ${r.method} $path');
  }
}

/// 가짜 서버와 임시 폴더를 쓰는 ProviderContainer용 override 묶음
Future<List<Override>> testOverrides(FakeBackend backend, Directory dir, {Duration? retry}) async {
  SharedPreferences.setMockInitialValues({'session': jsonEncode(sessionJson())});
  final prefs = await SharedPreferences.getInstance();
  return [
    preferencesProvider.overrideWithValue(prefs),
    apiProvider.overrideWithValue(backend.api),
    outboxDirectoryProvider.overrideWithValue(() async => dir),
    outboxRetryProvider.overrideWithValue(retry),
  ];
}
