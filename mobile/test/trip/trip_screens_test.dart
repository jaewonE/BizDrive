import 'dart:convert';
import 'dart:io';

import 'package:bizdrive/app.dart';
import 'package:bizdrive/core/session.dart';
import 'package:bizdrive/core/theme.dart';
import 'package:bizdrive/features/trip/outbox.dart';
import 'package:bizdrive/features/trip/trip_detail_screen.dart';
import 'package:bizdrive/features/trip/trip_support.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'fake_backend.dart';

class FakePicker implements PhotoPicker {
  String? next;
  @override
  Future<String?> pick(PhotoSource source) async => next;
  @override
  Future<String?> recoverLost() async => null;
}

void main() {
  late Directory dir;
  late Directory source;
  late FakeBackend backend;
  late FakePicker picker;

  setUp(() {
    dir = Directory.systemTemp.createTempSync('trip_ui_');
    source = Directory.systemTemp.createTempSync('trip_ui_src_');
    backend = FakeBackend();
    picker = FakePicker();
    addTearDown(() {
      dir.deleteSync(recursive: true);
      source.deleteSync(recursive: true);
    });
  });

  Future<List<Override>> overrides({Map<String, Object> prefs = const {}}) async {
    SharedPreferences.setMockInitialValues({'session': jsonEncode(sessionJson()), ...prefs});
    return [
      preferencesProvider.overrideWithValue(await SharedPreferences.getInstance()),
      apiProvider.overrideWithValue(backend.api),
      outboxDirectoryProvider.overrideWithValue(() async => dir),
      outboxRetryProvider.overrideWithValue(null),
      photoPickerProvider.overrideWithValue(picker),
    ];
  }

  void phone(WidgetTester tester, {double textScale = 1}) {
    tester.view.physicalSize = const Size(1170, 2532);
    tester.view.devicePixelRatio = 3;
    tester.platformDispatcher.textScaleFactorTestValue = textScale;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearAllTestValues);
  }

  Future<void> settle(WidgetTester tester, [int ms = 600]) async {
    for (var i = 0; i < ms ~/ 100; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
  }

  Future<void> openHome(WidgetTester tester, {Map<String, Object> prefs = const {'vehicle_id': 'v-1'}}) async {
    await tester.pumpWidget(ProviderScope(overrides: await overrides(prefs: prefs), child: const BizDriveApp()));
    await settle(tester);
  }

  Future<void> openDetail(WidgetTester tester, String id) async {
    await tester.pumpWidget(ProviderScope(
      overrides: await overrides(),
      child: MaterialApp(theme: buildTheme(), home: TripDetailScreen(tripId: id))));
    await settle(tester);
  }

  String photoFile() => (File('${source.path}/p.jpg')..writeAsBytesSync(List.generate(32, (i) => i))).path;

  group('운행 홈', () {
    testWidgets('마지막 차량과 출발 버튼을 보여 주고 진행 중 운행이 없으면 빈 상태를 보인다', (tester) async {
      phone(tester);
      await openHome(tester);
      expect(find.text('00가1001 · 카니발'), findsOneWidget);
      expect(find.text('출발 사진 찍기'), findsOneWidget);
      expect(find.text('사진 선택'), findsOneWidget);
      expect(find.text('진행 중인 운행이 없습니다'), findsOneWidget);
    });

    testWidgets('지금 시간대의 내 예약 차량이 마지막 차량보다 먼저다', (tester) async {
      phone(tester);
      backend.reservations = [{'id': 'r-1', 'status': 'CONFIRMED', 'vehicle': personalVehicleJson}];
      await openHome(tester);
      expect(find.text('12나3456 · 아반떼'), findsOneWidget);
    });

    testWidgets('차량이 없으면 출발 버튼이 비활성이다', (tester) async {
      phone(tester);
      await openHome(tester, prefs: const {});
      expect(find.text('차량을 선택하세요'), findsOneWidget);
      final button = tester.widget<ButtonStyleButton>(find.ancestor(of: find.text('출발 사진 찍기'), matching: find.bySubtype<ButtonStyleButton>()));
      expect(button.onPressed, isNull);
    });

    testWidgets('진행 중 운행 카드에 도착 사진, 이어서 입력, 사진 전송 대기가 보인다', (tester) async {
      phone(tester);
      backend.seedTrip('t-1')
        ..['missing_fields'] = ['origin', 'destination']
        ..['pending_upload_phases'] = ['DEPARTURE'];
      await openHome(tester);
      expect(find.text('도착 사진 찍기'), findsOneWidget);
      expect(find.text('사진 선택'), findsNWidgets(2));
      expect(find.text('이어서 입력'), findsOneWidget);
      expect(find.text('사진 전송 대기'), findsOneWidget);
    });

    testWidgets('목록 오류는 서버 메시지를 그대로 보여 준다', (tester) async {
      phone(tester);
      backend.listError = {'code': 'X', 'message': '목록을 불러오지 못했습니다'};
      await openHome(tester);
      expect(find.text('목록을 불러오지 못했습니다'), findsOneWidget);
      expect(find.text('다시 시도'), findsOneWidget);
    });

    testWidgets('사진을 고르면 전송을 기다리지 않고 운행 정보가 열린다', (tester) async {
      phone(tester);
      picker.next = photoFile();
      await openHome(tester);
      backend.offline = true;
      await tester.tap(find.text('출발 사진 찍기'));
      await settle(tester, 1000);
      expect(find.text('운행 정보'), findsWidgets);
      expect(find.text('읽는 중'), findsOneWidget);
      expect(find.text('사진 전송 대기'), findsWidgets);
      await tester.scrollUntilVisible(find.text('출발지'), 300, scrollable: find.byType(Scrollable).first);
      expect(find.text('출발지'), findsOneWidget);
    });

    testWidgets('글자를 두 배로 키워도 넘치지 않는다', (tester) async {
      phone(tester, textScale: 2);
      backend.seedTrip('t-1')
        ..['missing_fields'] = ['origin']
        ..['pending_upload_phases'] = ['DEPARTURE'];
      await openHome(tester);
      expect(tester.takeException(), isNull);
      expect(find.text('00가1001 · 카니발'), findsWidgets);
    });
  });

  group('운행 정보', () {
    testWidgets('판독이 끝나면 1초 간격 조회로 km가 나타난다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1');
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'});
      await openDetail(tester, 't-1');
      expect(find.text('읽는 중'), findsOneWidget);

      (trip['photos'] as List).first['analysis_status'] = 'RECOGNIZED';
      (trip['photos'] as List).first['ai_value_km'] = 25086;
      trip['departure_odo_km'] = 25086;
      await settle(tester, 1500);
      expect(find.text('25,086 km'), findsOneWidget);
      expect(find.text('자동 판독'), findsOneWidget);
    });

    testWidgets('확인 필요면 제안 값은 제안으로만 보이고 직접 입력과 다시 찍기가 나온다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1');
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'NEEDS_CHECK', km: null);
      (trip['photos'] as List).first['suggested_km'] = 25088;
      await openDetail(tester, 't-1');
      expect(find.text('확인 필요'), findsOneWidget);
      expect(find.text('읽은 값 25,088 km'), findsOneWidget);
      expect(find.text('직접 입력'), findsWidgets);
      expect(find.text('다시 찍기'), findsOneWidget);
      expect(find.byType(TextField).evaluate().where((e) => (e.widget as TextField).controller?.text == '25088'), isEmpty);
    });

    testWidgets('사용자가 먼저 입력한 ODO는 늦게 도착한 AI 값으로 덮이지 않는다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1');
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'});
      await openDetail(tester, 't-1');
      await tester.tap(find.text('직접 입력'));
      await settle(tester, 200);
      await tester.enterText(find.byType(TextField).first, '30000');
      // 저장 전에 AI 판독이 먼저 끝났다
      (trip['photos'] as List).first['analysis_status'] = 'RECOGNIZED';
      trip['departure_odo_km'] = 25086;
      await settle(tester, 1200);
      expect(find.text('30000'), findsOneWidget);
      expect(find.text('25086'), findsNothing);
    });

    testWidgets('입력을 멈추면 자동 저장되고 보낸 version을 기억한다', (tester) async {
      phone(tester);
      backend.seedTrip('t-1', version: 3);
      await openDetail(tester, 't-1');
      await tester.enterText(find.widgetWithText(TextField, '').at(1), '판교');
      await settle(tester, 500);
      expect(backend.calls.where((c) => c.startsWith('PATCH')), isEmpty);
      await settle(tester, 1500);
      expect(backend.calls.where((c) => c.startsWith('PATCH')), ['PATCH /v1/trips/t-1']);
      expect(backend.bodies['PATCH /v1/trips/t-1']!.single, {'version': 3, 'destination': '판교'});
      expect(backend.trips['t-1']!['version'], 4);
    });

    testWidgets('출발지 기본값은 직전 운행의 목적지다', (tester) async {
      phone(tester);
      backend.seedTrip('t-1');
      backend.tripList = [
        {...backend.view(backend.seedTrip('t-0', status: 'COMPLETED')), 'destination': '수원 센터'},
        backend.view(backend.trips['t-1']!),
      ];
      await openDetail(tester, 't-1');
      await settle(tester, 1500);
      expect(find.widgetWithText(TextField, '수원 센터'), findsOneWidget);
      expect(backend.trips['t-1']!['origin'], '수원 센터');
    });

    testWidgets('판독 조회는 60초 뒤 멈추고 당겨서 새로 고치라고 알린다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1');
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'});
      await openDetail(tester, 't-1');
      await tester.pump(const Duration(seconds: 70));
      for (var i = 0; i < 40; i++) {
        await tester.pump(const Duration(seconds: 2));
      }
      final count = backend.calls.where((c) => c == 'GET /v1/trips/t-1').length;
      expect(find.textContaining('당겨 새로 고치세요'), findsOneWidget);
      await tester.pump(const Duration(seconds: 120));
      expect(backend.calls.where((c) => c == 'GET /v1/trips/t-1').length, count);
      // 1초 간격 10번 + 3초 간격 약 17번 + 첫 조회
      expect(count, inInclusiveRange(25, 32));
    });

    testWidgets('도착 후에는 거리 없음, 경고를 보여 주고 개인차량은 유류비를 입력한다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1', vehicle: personalVehicleJson, status: 'COMPLETED', version: 5)
        ..['departure_odo_km'] = 25086
        ..['ended_at'] = '2026-12-19T10:00:00+09:00'
        ..['issues'] = [{'code': 'ZERO_DISTANCE', 'severity': 'WARNING', 'message': '이동거리가 0km입니다', 'details': {}}];
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'RECOGNIZED', km: 25086);
      backend.addPhoto(trip, 'ARRIVAL', {'id': 'ph-2'}, status: 'NEEDS_CHECK');
      await openDetail(tester, 't-1');
      expect(find.text('업무 문서번호'), findsOneWidget);
      await tester.scrollUntilVisible(find.text('유류비'), 300, scrollable: find.byType(Scrollable).first);
      expect(find.text('이동거리가 0km입니다'), findsOneWidget);
      expect(find.text('거리'), findsOneWidget);
      expect(find.text('-'), findsWidgets);
      await tester.enterText(find.byType(TextField).at(find.byType(TextField).evaluate().length - 2), '24320');
      await settle(tester, 2000);
      expect(backend.bodies['PATCH /v1/trips/t-1/expense']!.single, {'version': 5, 'fuel_cost': 24320});
    });

    testWidgets('법인차량은 주유 영수증의 AI 제안을 확인해야 저장된다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1', status: 'COMPLETED', version: 5)..['ended_at'] = '2026-12-19T10:00:00+09:00';
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'RECOGNIZED', km: 25086);
      backend.addPhoto(trip, 'ARRIVAL', {'id': 'ph-2'}, status: 'RECOGNIZED', km: 25214);
      (trip['refuels'] as List).add({
        'id': 'rf-1', 'trip_id': 't-1', 'trip_version': 5, 'liters': null, 'amount': null, 'card_type': null, 'analysis_status': 'RECOGNIZED',
        'check_reason': null, 'ai_liters': 45.2, 'ai_amount': 78000, 'suggested_card_type': 'CORPORATE', 'receipt_url': null});
      await openDetail(tester, 't-1');
      await tester.scrollUntilVisible(find.text('확인하고 저장'), 300, scrollable: find.byType(Scrollable).first);
      expect(find.text('읽은 값입니다. 맞는지 확인하고 저장하세요'), findsOneWidget);
      expect(backend.calls.where((c) => c.startsWith('PATCH /v1/refuels')), isEmpty);
      await tester.ensureVisible(find.text('확인하고 저장'));
      await tester.pump();
      await tester.tap(find.text('확인하고 저장'));
      await settle(tester, 800);
      expect(backend.bodies['PATCH /v1/refuels/rf-1']!.single, {'version': 5, 'liters': 45.2, 'amount': 78000, 'card_type': 'CORPORATE'});
      expect(find.text('확인됨'), findsOneWidget);
    });

    testWidgets('확인된 기록은 읽기만 한다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1', status: 'COMPLETED')..['review_status'] = 'CONFIRMED';
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'RECOGNIZED', km: 25086);
      trip['departure_odo_km'] = 25086;
      await openDetail(tester, 't-1');
      expect(find.text('확인된 기록'), findsOneWidget);
      expect(find.text('수정'), findsNothing);
      for (final e in find.byType(TextField).evaluate()) {
        expect((e.widget as TextField).enabled, isFalse);
      }
    });

    testWidgets('글자를 두 배로 키워도 넘치지 않는다', (tester) async {
      phone(tester, textScale: 2);
      final trip = backend.seedTrip('t-1', vehicle: personalVehicleJson, status: 'COMPLETED')..['ended_at'] = '2026-12-19T10:00:00+09:00';
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'NEEDS_CHECK');
      backend.addPhoto(trip, 'ARRIVAL', {'id': 'ph-2'}, status: 'RECOGNIZED', km: 25214);
      trip['issues'] = [{'code': 'ODO_GAP', 'severity': 'WARNING', 'message': '직전 도착 25,000km, 이번 출발 25,086km', 'details': {}}];
      await openDetail(tester, 't-1');
      for (var i = 0; i < 6; i++) {
        await tester.drag(find.byType(Scrollable).first, const Offset(0, -600));
        await tester.pump();
      }
      expect(tester.takeException(), isNull);
    });

    testWidgets('프로젝트 시트는 최근 사용, 2자 이상 300ms 검색, 완료 배지, 선택 유지·해제를 지원한다', (tester) async {
      phone(tester);
      backend.projects = [
        {'id': 'p-1', 'code': 'PRJ-01', 'name': '테스트 프로젝트 A', 'completed': false},
        {'id': 'p-2', 'code': 'PRJ-02', 'name': '완료 테스트 프로젝트 B', 'completed': true},
      ];
      final trip = backend.seedTrip('t-1', version: 2);
      trip['project'] = {'id': 'p-old', 'code': 'PRJ-99', 'name': '기존 선택 프로젝트', 'completed': false};
      await openDetail(tester, 't-1');

      final projectField = find.widgetWithText(TextField, 'PRJ-99 기존 선택 프로젝트');
      await tester.scrollUntilVisible(projectField, 300, scrollable: find.byType(Scrollable).first);
      await tester.ensureVisible(projectField);
      await settle(tester, 200);
      await tester.tap(projectField);
      await settle(tester, 400);

      expect(backend.projectQueries, [null]);
      expect(find.text('번호나 이름을 2자 이상 입력하세요'), findsWidgets);
      expect(find.text('최근 사용'), findsOneWidget);
      expect(find.text('현재 선택'), findsOneWidget);
      expect(find.text('PRJ-99 기존 선택 프로젝트'), findsWidgets);
      expect(find.text('완료'), findsOneWidget);

      final searchField = find.descendant(of: find.byType(BottomSheet), matching: find.byType(TextField));
      // 1자는 q 없이 유지
      await tester.enterText(searchField, 'P');
      await settle(tester, 500);
      expect(backend.projectQueries, [null]);

      // 2자 이상은 300ms 뒤 검색
      await tester.enterText(searchField, '02');
      await settle(tester, 200);
      expect(backend.projectQueries, [null]);
      await settle(tester, 300);
      expect(backend.projectQueries, [null, '02']);
      expect(find.text('PRJ-02 완료 테스트 프로젝트 B'), findsOneWidget);
      expect(find.text('PRJ-01 테스트 프로젝트 A'), findsNothing);
      // 이미 고른 프로젝트는 결과에 없어도 유지된다
      expect(find.text('PRJ-99 기존 선택 프로젝트'), findsWidgets);

      // 선택 해제
      await tester.tap(find.text('프로젝트 없음'));
      await settle(tester, 1200);
      expect(backend.bodies['PATCH /v1/trips/t-1']!.single['project_id'], isNull);
    });

    testWidgets('개인차량 경비는 비용 계정 변경 시 세부계정을 비우고 없는 계정은 숨긴다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1', vehicle: personalVehicleJson, status: 'COMPLETED', version: 4)
        ..['ended_at'] = '2026-12-19T10:00:00+09:00'
        ..['expense'] = {'account': null, 'sub_account': null, 'fuel_cost': null, 'toll': null};
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'RECOGNIZED', km: 1000);
      backend.addPhoto(trip, 'ARRIVAL', {'id': 'ph-2'}, status: 'RECOGNIZED', km: 1050);
      await openDetail(tester, 't-1');
      await tester.scrollUntilVisible(find.text('통행료'), 300, scrollable: find.byType(Scrollable).first);
      await tester.ensureVisible(find.byKey(const ValueKey('expense-account-')));
      await settle(tester, 200);

      // 세부계정이 있는 계정 선택
      await tester.tap(find.byKey(const ValueKey('expense-account-')));
      await settle(tester, 300);
      await tester.tap(find.text('여비교통비').last);
      await settle(tester, 300);
      expect(find.text('세부계정'), findsOneWidget);

      await tester.tap(find.byKey(const ValueKey('expense-sub-여비교통비-')));
      await settle(tester, 300);
      await tester.tap(find.text('출장비').last);
      await settle(tester, 1200);
      expect(backend.bodies['PATCH /v1/trips/t-1/expense']!.last, {
        'version': 4,
        'account': '여비교통비',
        'sub_account': '출장비',
      });

      // 세부계정이 없는 계정으로 변경하면 세부계정이 비워지고 칸이 숨겨진다
      await tester.tap(find.byKey(const ValueKey('expense-account-여비교통비')));
      await settle(tester, 300);
      await tester.tap(find.text('소모품비').last);
      await settle(tester, 1200);
      expect(find.text('세부계정'), findsNothing);
      expect(backend.bodies['PATCH /v1/trips/t-1/expense']!.last, {
        'version': 5,
        'account': '소모품비',
        'sub_account': null,
      });
    });

    testWidgets('비용 계정 목록 조회 실패 시에도 유류비·통행료는 저장된다', (tester) async {
      phone(tester);
      backend.expenseCategoriesError = {'code': 'ERP_DOWN', 'message': 'ERP 연결 실패'};
      final trip = backend.seedTrip('t-1', vehicle: personalVehicleJson, status: 'COMPLETED', version: 3)
        ..['ended_at'] = '2026-12-19T10:00:00+09:00';
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'RECOGNIZED', km: 1000);
      backend.addPhoto(trip, 'ARRIVAL', {'id': 'ph-2'}, status: 'RECOGNIZED', km: 1020);
      await openDetail(tester, 't-1');
      await tester.scrollUntilVisible(find.text('통행료'), 300, scrollable: find.byType(Scrollable).first);
      expect(find.text('목록을 불러오지 못했습니다'), findsOneWidget);

      final fields = find.byType(TextField);
      final count = fields.evaluate().length;
      await tester.enterText(fields.at(count - 2), '12000');
      await tester.enterText(fields.at(count - 1), '2500');
      await settle(tester, 1500);
      expect(backend.bodies['PATCH /v1/trips/t-1/expense']!.single, {
        'version': 3,
        'fuel_cost': 12000,
        'toll': 2500,
      });
    });
  });
}
