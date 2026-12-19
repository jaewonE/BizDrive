import 'dart:convert';

import 'package:bizdrive/core/api.dart';
import 'package:bizdrive/core/session.dart';
import 'package:bizdrive/core/theme.dart';
import 'package:bizdrive/features/records/records_screen.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

Map<String, dynamic> _tripJson({
  required String id,
  required String kind,
  required String plateNo,
  required String model,
  String? origin,
  String? destination,
  int? distanceKm,
  String status = 'COMPLETED',
  String reviewStatus = 'UNCONFIRMED',
  List<String> pendingUploadPhases = const [],
  List<Map<String, dynamic>> issues = const [],
}) => {
      'id': id,
      'vehicle': {
        'id': 'v-$id',
        'kind': kind,
        'plate_no': plateNo,
        'model': model,
        'status': 'ACTIVE',
        'owner_id': null,
        'current_odo_km': 25000,
      },
      'employee': {'id': 'emp-1', 'name': '가상갑', 'department': '영업팀'},
      'department': '영업팀',
      'project': null,
      'reservation_id': null,
      'status': status,
      'origin': origin,
      'waypoints': <String>[],
      'destination': destination,
      'started_at': '2026-12-19T09:00:00+09:00',
      'ended_at': status == 'COMPLETED' ? '2026-12-19T11:00:00+09:00' : null,
      'document_no': null,
      'departure_odo_km': 25000,
      'departure_odo_source': 'AI',
      'arrival_odo_km': distanceKm == null ? null : 25000 + distanceKm,
      'arrival_odo_source': distanceKm == null ? null : 'AI',
      'distance_km': distanceKm,
      'review_status': reviewStatus,
      'pending_upload_phases': pendingUploadPhases,
      'missing_fields': <String>[],
      'issues': issues,
      'expense': null,
      'version': 1,
    };

void main() {
  testWidgets('운행 목록 표시, 사진 전송 대기, 경고 수, 더 불러오기, 상세 이동', (tester) async {
    final requestedPages = <String?>[];
    final mockHttp = MockClient((request) async {
      if (request.url.path == '/v1/trips') {
        final page = request.url.queryParameters['page'];
        requestedPages.add(page);
        if (page == '1') {
          return http.Response.bytes(
            utf8.encode(jsonEncode({
              'total': 2,
              'items': [
                _tripJson(
                  id: 't-1',
                  kind: 'CORPORATE',
                  plateNo: '00가1001',
                  model: '카니발',
                  origin: '본사',
                  destination: '판교',
                  distanceKm: 42,
                  reviewStatus: 'UNCONFIRMED',
                  pendingUploadPhases: ['ARRIVAL'],
                  issues: [
                    {'code': 'ODO_GAP', 'severity': 'WARNING', 'message': '직전 도착과 다릅니다', 'details': {}},
                  ],
                ),
              ],
            })),
            200,
            headers: {'content-type': 'application/json; charset=utf-8'},
          );
        }
        return http.Response.bytes(
          utf8.encode(jsonEncode({
            'total': 2,
            'items': [
              _tripJson(
                id: 't-2',
                kind: 'PERSONAL',
                plateNo: '12나3456',
                model: '쏘나타',
                origin: '집',
                destination: '고객사',
                distanceKm: 18,
                reviewStatus: 'CONFIRMED',
              ),
            ],
          })),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }
      return http.Response('{}', 404);
    });

    final router = GoRouter(
      initialLocation: '/records',
      routes: [
        GoRoute(path: '/records', builder: (_, _) => const RecordsScreen()),
        GoRoute(
          path: '/trips/:id',
          builder: (_, state) => Scaffold(body: Text('DETAIL:${state.pathParameters['id']}')),
        ),
      ],
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
        ],
        child: MaterialApp.router(theme: buildTheme(), routerConfig: router),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('법인'), findsOneWidget);
    expect(find.text('00가1001'), findsOneWidget);
    expect(find.text('본사 → 판교'), findsOneWidget);
    expect(find.text('42 km'), findsOneWidget);
    expect(find.text('사진 전송 대기'), findsOneWidget);
    expect(find.text('미확인'), findsOneWidget);
    expect(find.text('경고 1건'), findsOneWidget);
    expect(find.text('더 불러오기'), findsOneWidget);

    await tester.tap(find.text('더 불러오기'));
    await tester.pumpAndSettle();

    expect(requestedPages, ['1', '2']);
    expect(find.text('개인'), findsOneWidget);
    expect(find.text('12나3456'), findsOneWidget);
    expect(find.text('확인됨'), findsOneWidget);
    expect(find.text('더 불러오기'), findsNothing);

    await tester.tap(find.text('00가1001'));
    await tester.pumpAndSettle();

    expect(find.text('DETAIL:t-1'), findsOneWidget);
  });

  testWidgets('빈 상태 표시', (tester) async {
    final mockHttp = MockClient((request) async {
      return http.Response.bytes(
        utf8.encode(jsonEncode({'total': 0, 'items': []})),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
    });

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          apiProvider.overrideWithValue(ApiClient(client: mockHttp)),
        ],
        child: MaterialApp(theme: buildTheme(), home: const RecordsScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('운행 기록이 없습니다'), findsOneWidget);
  });
}
