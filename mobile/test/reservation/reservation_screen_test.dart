import 'dart:convert';

import 'package:bizdrive/core/api.dart';
import 'package:bizdrive/core/session.dart';
import 'package:bizdrive/core/theme.dart';
import 'package:bizdrive/features/reservation/reservation_screen.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

class _FakeSessionController extends SessionController {
  @override
  Session? build() => Session(
        token: 'tok-test',
        expiresAt: DateTime.now().add(const Duration(hours: 1)),
        employeeId: 'emp-me',
        name: '나직원',
        department: '개발팀',
      );
}

void main() {
  final vehicleA = {
    'id': 'v-a',
    'kind': 'CORPORATE',
    'plate_no': '00가1001',
    'model': '카니발',
    'status': 'ACTIVE',
    'owner_id': null,
    'current_odo_km': 25000,
  };
  final vehicleB = {
    'id': 'v-b',
    'kind': 'CORPORATE',
    'plate_no': '00가1002',
    'model': '아이오닉 5',
    'status': 'ACTIVE',
    'owner_id': null,
    'current_odo_km': 12000,
  };

  testWidgets('예약 충돌(409 RESERVATION_OVERLAP) 시 충돌 정보·빈 차량 표시 후 빈 차량으로 즉시 예약', (tester) async {
    final postedBodies = <Map<String, dynamic>>[];

    final mockHttp = MockClient((request) async {
      if (request.url.path == '/v1/vehicles') {
        return http.Response.bytes(
          utf8.encode(jsonEncode([vehicleA, vehicleB])),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      if (request.url.path == '/v1/reservations' && request.method == 'GET') {
        return http.Response.bytes(
          utf8.encode(jsonEncode([])),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      if (request.url.path == '/v1/reservations' && request.method == 'POST') {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        postedBodies.add(body);
        if (body['vehicle_id'] == 'v-a') {
          return http.Response.bytes(
            utf8.encode(jsonEncode({
              'code': 'RESERVATION_OVERLAP',
              'message': '김민지 님이 12/20 09:00~10:00에 예약했습니다',
              'conflicts': [
                {
                  'id': 'r-conflict',
                  'vehicle': {
                    'id': 'v-a',
                    'kind': 'CORPORATE',
                    'plate_no': '00가1001',
                    'model': '카니발',
                  },
                  'employee': {
                    'id': 'emp-other',
                    'name': '김민지',
                    'department': '영업팀',
                  },
                  'starts_at': '2026-12-20T09:00:00+09:00',
                  'ends_at': '2026-12-20T10:00:00+09:00',
                  'purpose': '거래처 방문',
                  'status': 'CONFIRMED',
                  'cancel_reason': null,
                  'version': 1,
                },
              ],
              'available_vehicles': [
                {
                  'id': 'v-b',
                  'kind': 'CORPORATE',
                  'plate_no': '00가1002',
                  'model': '아이오닉 5',
                },
              ],
            })),
            409,
            headers: {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response.bytes(
          utf8.encode(jsonEncode({
            'id': 'r-new',
            'vehicle': vehicleB,
            'employee': {'id': 'emp-me', 'name': '나직원', 'department': '개발팀'},
            'starts_at': body['starts_at'],
            'ends_at': body['ends_at'],
            'purpose': body['purpose'],
            'status': 'CONFIRMED',
            'cancel_reason': null,
            'version': 1,
          })),
          201,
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
        child: MaterialApp(theme: buildTheme(), home: const ReservationScreen()),
      ),
    );
    await tester.pumpAndSettle();

    // 하단 예약하기 버튼으로 시트 열기
    await tester.tap(find.widgetWithText(FilledButton, '예약하기'));
    await tester.pumpAndSettle();

    // 시트 안에서 예약하기 클릭 -> 409 RESERVATION_OVERLAP 발생
    await tester.tap(find.widgetWithText(FilledButton, '예약하기').last);
    await tester.pumpAndSettle();

    expect(find.text('김민지 님이 12/20 09:00~10:00에 예약했습니다'), findsOneWidget);
    expect(find.textContaining('김민지 · 12/20 09:00 ~ 12/20 10:00'), findsOneWidget);
    expect(find.text('00가1002 · 아이오닉 5'), findsOneWidget);

    // 빈 차량 탭 -> 바로 v-b로 예약 요청 전송
    final availableBtn = find.widgetWithText(FilledButton, '00가1002 · 아이오닉 5');
    await tester.ensureVisible(availableBtn);
    await tester.pumpAndSettle();
    await tester.tap(availableBtn);
    await tester.pumpAndSettle();

    expect(postedBodies.length, 2);
    expect(postedBodies[0]['vehicle_id'], 'v-a');
    expect(postedBodies[1]['vehicle_id'], 'v-b');
  });

  testWidgets('운행 중인 차량은 배지로 표시하고 예약 창에서 뺀다. 저장이 VEHICLE_IN_USE로 거절되면 안내하고 목록을 다시 받는다', (tester) async {
    var vehicleFetches = 0;
    var usage = <String, dynamic>{
      'state': 'IN_USE', 'employee_name': '김운행', 'starts_at': '2026-12-19T09:30:00+09:00', 'ends_at': null};
    final json = {'content-type': 'application/json; charset=utf-8'};
    final mockHttp = MockClient((request) async {
      if (request.url.path == '/v1/vehicles') {
        vehicleFetches++;
        return http.Response.bytes(utf8.encode(jsonEncode([{...vehicleA, 'usage': usage}, vehicleB])), 200, headers: json);
      }
      if (request.url.path == '/v1/reservations' && request.method == 'GET') {
        return http.Response.bytes(utf8.encode(jsonEncode([])), 200, headers: json);
      }
      if (request.url.path == '/v1/reservations' && request.method == 'POST') {
        return http.Response.bytes(
          utf8.encode(jsonEncode({'code': 'VEHICLE_IN_USE', 'message': '이운전 님이 12/19 09:50에 운행을 시작한 차량입니다'})),
          409, headers: json);
      }
      return http.Response('{}', 404);
    });
    await tester.pumpWidget(ProviderScope(
      overrides: [
        apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
        sessionProvider.overrideWith(_FakeSessionController.new),
      ],
      child: MaterialApp(theme: buildTheme(), home: const ReservationScreen())));
    await tester.pumpAndSettle();

    expect(find.text('운행 중 · 김운행'), findsOneWidget);
    final fetchedBefore = vehicleFetches;
    await tester.tap(find.widgetWithText(FilledButton, '예약하기'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, '예약하기').last);
    await tester.pumpAndSettle();

    expect(find.text('이운전 님이 12/19 09:50에 운행을 시작한 차량입니다'), findsOneWidget);
    expect(find.text('차량 예약'), findsNothing);
    expect(vehicleFetches, greaterThan(fetchedBefore));
  });

  testWidgets('내 예약 변경·취소 시 version 포함 전송', (tester) async {
    final now = DateTime.now();
    final start = DateTime(now.year, now.month, now.day, 10);
    final end = start.add(const Duration(hours: 2));
    Map<String, dynamic>? patchBody;
    Map<String, dynamic>? cancelBody;

    final mockHttp = MockClient((request) async {
      if (request.url.path == '/v1/vehicles') {
        return http.Response.bytes(
          utf8.encode(jsonEncode([vehicleA])),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      if (request.url.path == '/v1/reservations' && request.method == 'GET') {
        return http.Response.bytes(
          utf8.encode(jsonEncode([
            {
              'id': 'r-mine',
              'vehicle': vehicleA,
              'employee': {'id': 'emp-me', 'name': '나직원', 'department': '개발팀'},
              'starts_at': start.toUtc().toIso8601String(),
              'ends_at': end.toUtc().toIso8601String(),
              'purpose': '출장',
              'status': 'CONFIRMED',
              'cancel_reason': null,
              'version': 3,
            },
          ])),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      if (request.url.path == '/v1/reservations/r-mine' && request.method == 'PATCH') {
        patchBody = jsonDecode(request.body) as Map<String, dynamic>;
        return http.Response.bytes(
          utf8.encode(jsonEncode({
            'id': 'r-mine',
            'vehicle': vehicleA,
            'employee': {'id': 'emp-me', 'name': '나직원', 'department': '개발팀'},
            'starts_at': start.toUtc().toIso8601String(),
            'ends_at': end.toUtc().toIso8601String(),
            'purpose': patchBody!['purpose'],
            'status': 'CONFIRMED',
            'cancel_reason': null,
            'version': 4,
          })),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      if (request.url.path == '/v1/reservations/r-mine/cancel' && request.method == 'POST') {
        cancelBody = jsonDecode(request.body) as Map<String, dynamic>;
        return http.Response.bytes(
          utf8.encode(jsonEncode({
            'id': 'r-mine',
            'vehicle': vehicleA,
            'employee': {'id': 'emp-me', 'name': '나직원', 'department': '개발팀'},
            'starts_at': start.toUtc().toIso8601String(),
            'ends_at': end.toUtc().toIso8601String(),
            'purpose': '출장',
            'status': 'CANCELLED',
            'cancel_reason': null,
            'version': 4,
          })),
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
        child: MaterialApp(theme: buildTheme(), home: const ReservationScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('내 예약'), findsOneWidget);
    await tester.tap(find.text('내 예약'));
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField), '외근');
    final saveBtn = find.widgetWithText(FilledButton, '예약 변경');
    await tester.ensureVisible(saveBtn);
    await tester.pumpAndSettle();
    await tester.tap(saveBtn);
    await tester.pumpAndSettle();
    expect(patchBody?['version'], 3);
    expect(patchBody?['purpose'], '외근');

    // 다시 열고 취소
    await tester.tap(find.text('내 예약'));
    await tester.pumpAndSettle();
    final cancelBtn = find.widgetWithText(FilledButton, '예약 취소');
    await tester.ensureVisible(cancelBtn);
    await tester.pumpAndSettle();
    await tester.tap(cancelBtn);
    await tester.pumpAndSettle();
    await tester.tap(find.text('취소하기'));
    await tester.pumpAndSettle();
    expect(cancelBody?['version'], 3);
  });

  testWidgets('예약자가 출발하지 않은 예약은 출발 대기, 끝난 뒤에는 미이용 배지를 단다', (tester) async {
    final now = DateTime.now();
    final day = DateTime(now.year, now.month, now.day);
    Map<String, Object?> reservation(String id, int hour, String? useState) => {
          'id': id,
          'vehicle': vehicleA,
          'employee': {'id': 'emp-other', 'name': '김민지', 'department': '영업팀'},
          'starts_at': day.add(Duration(hours: hour)).toUtc().toIso8601String(),
          'ends_at': day.add(Duration(hours: hour + 1)).toUtc().toIso8601String(),
          'purpose': null,
          'status': 'CONFIRMED',
          'cancel_reason': null,
          'version': 1,
          'use_state': useState,
        };
    final mockHttp = MockClient((request) async {
      final body = switch (request.url.path) {
        '/v1/vehicles' => [vehicleA],
        '/v1/reservations' => [reservation('r-wait', 9, 'WAITING'), reservation('r-unused', 11, 'UNUSED'), reservation('r-plain', 14, null)],
        _ => null,
      };
      if (body == null) return http.Response('{}', 404);
      return http.Response.bytes(utf8.encode(jsonEncode(body)), 200, headers: {'content-type': 'application/json; charset=utf-8'});
    });

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
          sessionProvider.overrideWith(_FakeSessionController.new),
        ],
        child: MaterialApp(theme: buildTheme(), home: const ReservationScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('출발 대기'), findsOneWidget);
    expect(find.text('미이용'), findsOneWidget);
  });

  testWidgets('화면을 연 채로 두면 5초마다 다시 받아 출발 대기로 바뀐다', (tester) async {
    final now = DateTime.now();
    final day = DateTime(now.year, now.month, now.day);
    var calls = 0;
    final mockHttp = MockClient((request) async {
      Object? body;
      if (request.url.path == '/v1/vehicles') body = [vehicleA];
      if (request.url.path == '/v1/reservations') {
        calls++;
        body = [{
          'id': 'r-1', 'vehicle': vehicleA, 'employee': {'id': 'emp-other', 'name': '김민지', 'department': '영업팀'},
          'starts_at': day.add(const Duration(hours: 9)).toUtc().toIso8601String(),
          'ends_at': day.add(const Duration(hours: 10)).toUtc().toIso8601String(),
          'purpose': null, 'status': 'CONFIRMED', 'cancel_reason': null, 'version': 1,
          'use_state': calls == 1 ? null : 'WAITING',
        }];
      }
      if (body == null) return http.Response('{}', 404);
      return http.Response.bytes(utf8.encode(jsonEncode(body)), 200, headers: {'content-type': 'application/json; charset=utf-8'});
    });

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
          sessionProvider.overrideWith(_FakeSessionController.new),
        ],
        child: MaterialApp(theme: buildTheme(), home: const ReservationScreen()),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('출발 대기'), findsNothing);

    await tester.pump(const Duration(seconds: 6));
    await tester.pumpAndSettle();
    expect(find.text('출발 대기'), findsOneWidget);
    expect(find.byType(CircularProgressIndicator), findsNothing);
  });
}
