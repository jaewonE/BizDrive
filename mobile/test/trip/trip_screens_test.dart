import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:bizdrive/app.dart';
import 'package:bizdrive/core/models.dart';
import 'package:bizdrive/core/session.dart';
import 'package:bizdrive/core/theme.dart';
import 'package:bizdrive/features/trip/outbox.dart';
import 'package:bizdrive/features/trip/trip_detail_screen.dart';
import 'package:bizdrive/features/trip/trip_support.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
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

/// 1x1 투명 PNG. 네트워크 이미지 시험에 쓴다.
const _png1x1 = <int>[
  0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0x00, 0x00, 0x00, 0x0D,
  0x49, 0x48, 0x44, 0x52, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
  0x08, 0x06, 0x00, 0x00, 0x00, 0x1F, 0x15, 0xC4, 0x89, 0x00, 0x00, 0x00,
  0x0A, 0x49, 0x44, 0x41, 0x54, 0x78, 0x9C, 0x63, 0x00, 0x01, 0x00, 0x00,
  0x05, 0x00, 0x01, 0x0D, 0x0A, 0x2D, 0xB4, 0x00, 0x00, 0x00, 0x00, 0x49,
  0x45, 0x4E, 0x44, 0xAE, 0x42, 0x60, 0x82,
];

class _FakeImageHttpClient implements HttpClient {
  _FakeImageHttpClient(this.failingPaths);
  final Set<String> failingPaths;

  @override
  bool autoUncompress = true;

  @override
  Future<HttpClientRequest> getUrl(Uri url) async =>
      _FakeImageRequest(failingPaths.contains(url.path));

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _FakeImageRequest implements HttpClientRequest {
  _FakeImageRequest(this.fail);
  final bool fail;

  @override
  final HttpHeaders headers = _FakeHeaders();

  @override
  Future<HttpClientResponse> close() async => _FakeImageResponse(fail);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _FakeHeaders implements HttpHeaders {
  @override
  void add(String name, Object value, {bool preserveHeaderCase = false}) {}
  @override
  void set(String name, Object value, {bool preserveHeaderCase = false}) {}
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _FakeImageResponse extends Stream<List<int>> implements HttpClientResponse {
  _FakeImageResponse(this.fail);
  final bool fail;

  @override
  int get statusCode => fail ? 404 : 200;
  @override
  int get contentLength => fail ? 0 : _png1x1.length;
  @override
  HttpClientResponseCompressionState get compressionState => HttpClientResponseCompressionState.notCompressed;
  @override
  final HttpHeaders headers = _FakeHeaders();

  @override
  StreamSubscription<List<int>> listen(
    void Function(List<int> event)? onData, {
    Function? onError,
    void Function()? onDone,
    bool? cancelOnError,
  }) =>
      Stream<List<int>>.fromIterable(fail ? const <List<int>>[] : const [_png1x1])
          .listen(onData, onError: onError, onDone: onDone, cancelOnError: cancelOnError);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  late Directory dir;
  late Directory source;
  late FakeBackend backend;
  late FakePicker picker;

  setUp(() {
    PaintingBinding.instance.imageCache.clear();
    dir = Directory.systemTemp.createTempSync('trip_ui_');
    source = Directory.systemTemp.createTempSync('trip_ui_src_');
    backend = FakeBackend();
    picker = FakePicker();
    addTearDown(() {
      dir.deleteSync(recursive: true);
      source.deleteSync(recursive: true);
    });
  });

  Future<List<Override>> overrides({Map<String, Object> prefs = const {}, bool resetPrefs = true}) async {
    if (resetPrefs) {
      SharedPreferences.setMockInitialValues({'session': jsonEncode(sessionJson()), ...prefs});
    }
    return [
      preferencesProvider.overrideWithValue(await SharedPreferences.getInstance()),
      apiProvider.overrideWithValue(backend.api),
      loginApiProvider.overrideWithValue(backend.api),
      outboxDirectoryProvider.overrideWithValue(() async => dir),
      outboxRetryProvider.overrideWithValue(null),
      photoPickerProvider.overrideWithValue(picker),
    ];
  }

  void phone(WidgetTester tester, {double textScale = 1, Size logicalSize = const Size(390, 844), FakeViewPadding padding = FakeViewPadding.zero}) {
    tester.view.devicePixelRatio = 3;
    tester.view.physicalSize = logicalSize * 3;
    tester.view.padding = padding;
    tester.view.viewPadding = padding;
    tester.platformDispatcher.textScaleFactorTestValue = textScale;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearAllTestValues);
  }

  Color? buttonBg(WidgetTester tester, String label) {
    final button = tester.widget<FilledButton>(
      find.ancestor(of: find.text(label), matching: find.byType(FilledButton)),
    );
    return button.style?.backgroundColor?.resolve(const {});
  }

  ButtonStyleButton buttonOf(WidgetTester tester, String label) => tester.widget<ButtonStyleButton>(
    find.ancestor(of: find.text(label), matching: find.bySubtype<ButtonStyleButton>()),
  );

  Future<void> settle(WidgetTester tester, [int ms = 600]) async {
    for (var i = 0; i < ms ~/ 100; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
  }

  Future<void> openHome(WidgetTester tester, {Map<String, Object> prefs = const {'vehicle_id': 'v-1'}}) async {
    await tester.pumpWidget(ProviderScope(overrides: await overrides(prefs: prefs), child: const BizDriveApp()));
    await settle(tester);
  }

  Future<void> openDetail(WidgetTester tester, String id, {Key? key, Map<String, Object> prefs = const {}, bool resetPrefs = true}) async {
    await tester.pumpWidget(ProviderScope(
      overrides: await overrides(prefs: prefs, resetPrefs: resetPrefs),
      child: MaterialApp(theme: buildTheme(), home: TripDetailScreen(key: key, tripId: id))));
    await settle(tester);
  }

  String photoFile() => (File('${source.path}/p.jpg')..writeAsBytesSync(List.generate(32, (i) => i))).path;

  for (final scale in [1.0, 2.0]) {
    testWidgets('설정 탭 및 로그아웃 (글자 $scale 배)', (tester) async {
      phone(tester, logicalSize: const Size(393, 852));
      await openHome(tester);
      expect(find.byType(NavigationDestination), findsNWidgets(4));
      expect(find.widgetWithText(AppBar, '시험 사용자'), findsOneWidget);
      await tester.tap(find.byIcon(Icons.settings_outlined));
      await settle(tester);
      tester.platformDispatcher.textScaleFactorTestValue = scale;
      await settle(tester);
      expect(find.text('현재 사용자'), findsOneWidget);
      expect(find.text('시험 사용자'), findsOneWidget);
      expect(find.text('시험팀'), findsOneWidget);
      final logout = find.widgetWithText(FilledButton, '로그아웃');
      expect(logout, findsOneWidget);
      expect(tester.getBottomLeft(logout).dy, greaterThan(700));
      expect(tester.getBottomLeft(logout).dy, lessThan(tester.getTopLeft(find.byType(NavigationBar)).dy));
      expect(tester.takeException(), isNull);
      await tester.tap(logout);
      await settle(tester);
      expect(find.text('로그아웃할까요?'), findsOneWidget);
      await tester.tap(find.text('취소'));
      await settle(tester);
      expect(logout, findsOneWidget);
      await tester.tap(logout);
      await settle(tester);
      await tester.tap(find.widgetWithText(TextButton, '로그아웃'));
      await settle(tester);
      expect(find.text('사용자 선택'), findsOneWidget);
      expect(tester.takeException(), isNull);
      tester.platformDispatcher.textScaleFactorTestValue = 1;
      await settle(tester);
      await tester.tap(find.text('가상 사용자'));
      await settle(tester);
      await tester.tap(find.text('시작하기'));
      await settle(tester);
      expect(find.widgetWithText(AppBar, '가상 사용자'), findsOneWidget);
      expect(find.text('시험 사용자'), findsNothing);
      await tester.tap(find.byIcon(Icons.settings_outlined));
      await settle(tester);
      expect(find.text('가상 사용자'), findsOneWidget);
      expect(find.text('가상팀'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  group('운행 홈', () {
    testWidgets('좁은 화면과 글자 두 배에서 긴 사용자 이름을 줄임표로 표시한다', (tester) async {
      phone(tester, textScale: 2, logicalSize: const Size(320, 700));
      const name = '아주 긴 이름을 가진 가상의 시험 사용자';
      final saved = sessionJson();
      saved['employee']['name'] = name;
      await openHome(tester, prefs: {'session': jsonEncode(saved)});
      final label = tester.widget<Text>(find.text(name));
      expect(label.maxLines, 1);
      expect(label.overflow, TextOverflow.ellipsis);
      expect(tester.takeException(), isNull);
    });

    testWidgets('마지막 차량과 운행 시작 버튼을 보여 주고 진행 중 운행이 없으면 빈 상태를 보인다', (tester) async {
      phone(tester);
      await openHome(tester);
      expect(find.text('00가1001 · 카니발'), findsOneWidget);
      expect(find.text('운행 시작'), findsOneWidget);
      expect(find.text('출발 사진 찍기'), findsNothing);
      expect(find.text('진행 중인 운행이 없습니다'), findsOneWidget);
      expect(buttonBg(tester, '운행 시작'), isNull); // 기본 테마 주 색(brand)
    });

    testWidgets('지금 시간대의 내 예약 차량이 마지막 차량보다 먼저다', (tester) async {
      phone(tester);
      backend.reservations = [{'id': 'r-1', 'status': 'CONFIRMED', 'vehicle': personalVehicleJson}];
      await openHome(tester);
      expect(find.text('12나3456 · 아반떼'), findsOneWidget);
    });

    testWidgets('차량이 없으면 운행 시작 버튼이 비활성이다', (tester) async {
      phone(tester);
      await openHome(tester, prefs: const {});
      expect(find.text('차량을 선택하세요'), findsOneWidget);
      expect(buttonOf(tester, '운행 시작').onPressed, isNull);
    });

    testWidgets('경로 단계 운행 카드에는 이어서 입력만 보이고 도착 사진 버튼은 없다', (tester) async {
      phone(tester);
      backend.seedTrip('t-1')
        ..['missing_fields'] = ['origin', 'destination']
        ..['pending_upload_phases'] = ['DEPARTURE'];
      await openHome(tester);
      expect(find.text('이어서 입력'), findsOneWidget);
      expect(find.text('사진 전송 대기'), findsOneWidget);
      expect(find.text('도착 사진 찍기'), findsNothing);
      expect(find.text('도착 사진 선택'), findsNothing);
      expect(find.text('이동 중'), findsNothing);
    });

    testWidgets('이동 단계 운행 카드에는 이동 중 배지와 도착 사진 버튼이 보인다', (tester) async {
      phone(tester);
      backend.seedTrip('t-1')['pending_upload_phases'] = ['DEPARTURE'];
      await openHome(tester, prefs: const {'vehicle_id': 'v-1', 'moving_trip_ids': ['t-1']});
      expect(find.text('이동 중'), findsOneWidget);
      expect(find.text('도착 사진 찍기'), findsOneWidget);
      expect(find.text('도착 사진 선택'), findsOneWidget);
      expect(find.text('사진 전송 대기'), findsOneWidget);
      expect(buttonBg(tester, '도착 사진 찍기'), AppColors.brand);
      expect(buttonBg(tester, '운행 시작'), AppColors.blue100);
    });

    testWidgets('iPhone 393x852 안전 영역에서 이동 중 운행 카드 전체가 스크롤 없이 보이고 버튼이 한 줄에 놓인다', (tester) async {
      phone(
        tester,
        logicalSize: const Size(393, 852),
        padding: const FakeViewPadding(top: 59 * 3, bottom: 34 * 3),
      );
      backend.seedTrip('t-1')['pending_upload_phases'] = ['DEPARTURE'];
      await openHome(tester, prefs: const {'vehicle_id': 'v-1', 'moving_trip_ids': ['t-1']});
      expect(tester.takeException(), isNull);

      final arriveCam = find.ancestor(of: find.text('도착 사진 찍기'), matching: find.byType(FilledButton));
      final arrivePick = find.ancestor(of: find.text('도착 사진 선택'), matching: find.byType(FilledButton));
      final startBtn = find.ancestor(of: find.text('운행 시작'), matching: find.byType(FilledButton));

      final arriveCamRect = tester.getRect(arriveCam);
      final arrivePickRect = tester.getRect(arrivePick);
      final startRect = tester.getRect(startBtn);

      expect(arriveCamRect.top, arrivePickRect.top);
      expect(arriveCamRect.height, greaterThanOrEqualTo(48));
      expect(arrivePickRect.height, greaterThanOrEqualTo(48));
      expect(startRect.height, greaterThanOrEqualTo(48));
      expect(arriveCamRect.bottom, lessThanOrEqualTo(startRect.top));
    });

    testWidgets('좁은 화면에서는 도착 버튼 쌍이 세로로 바뀌어 넘치지 않는다', (tester) async {
      phone(tester, logicalSize: const Size(320, 700));
      backend.seedTrip('t-1')['pending_upload_phases'] = ['DEPARTURE'];
      await openHome(tester, prefs: const {'vehicle_id': 'v-1', 'moving_trip_ids': ['t-1']});
      expect(tester.takeException(), isNull);

      final arriveCamRect = tester.getRect(find.ancestor(of: find.text('도착 사진 찍기'), matching: find.byType(FilledButton)));
      final arrivePickRect = tester.getRect(find.ancestor(of: find.text('도착 사진 선택'), matching: find.byType(FilledButton)));

      expect(arrivePickRect.top, greaterThanOrEqualTo(arriveCamRect.bottom));
      expect(arriveCamRect.height, greaterThanOrEqualTo(48));
    });

    testWidgets('목록 오류는 서버 메시지를 그대로 보여 준다', (tester) async {
      phone(tester);
      backend.listError = {'code': 'X', 'message': '목록을 불러오지 못했습니다'};
      await openHome(tester);
      expect(find.text('목록을 불러오지 못했습니다'), findsOneWidget);
      expect(find.text('다시 시도'), findsOneWidget);
    });

    testWidgets('운행 시작을 누르면 출발 사진 시트가 열리고 사진을 고르면 바로 경로 단계가 열린다', (tester) async {
      phone(tester);
      picker.next = photoFile();
      await openHome(tester);
      backend.offline = true;
      await tester.tap(find.text('운행 시작'));
      await settle(tester, 400);
      expect(find.text('출발 사진'), findsOneWidget);
      expect(find.text('사진 찍기'), findsOneWidget);
      expect(find.text('사진 선택'), findsOneWidget);
      await tester.tap(find.text('사진 찍기'));
      await settle(tester, 1000);
      expect(find.text('운행 정보'), findsWidgets);
      expect(find.text('읽는 중'), findsOneWidget);
      expect(find.text('사진 전송 대기'), findsWidgets);
      expect(find.text('이동 시작'), findsOneWidget);
      expect(find.text('도착 사진 찍기'), findsNothing);
      await tester.scrollUntilVisible(find.text('출발지'), 300, scrollable: find.byType(Scrollable).first);
      expect(find.text('출발지'), findsOneWidget);
    });

    testWidgets('사용 중이거나 예약된 차량이면 운행 시작을 막고 사유를 보여 준다', (tester) async {
      phone(tester);
      backend.vehicle = {
        ...vehicleJson,
        'usage': {'state': 'RESERVED', 'employee_name': '가상 사용자', 'starts_at': '2026-12-19T10:00:00+09:00', 'ends_at': '2026-12-19T11:30:00+09:00'},
      };
      await openHome(tester);
      expect(buttonOf(tester, '운행 시작').onPressed, isNull);
      expect(find.textContaining('예약 · 가상 사용자 · 10:00~11:30'), findsOneWidget);
    });

    testWidgets('서버가 이미 사용 중인 차량이라 거절하면 대화상자를 보이고 선택을 풀고 처음 화면으로 돌아간다', (tester) async {
      phone(tester);
      picker.next = photoFile();
      backend.rejectStart = {'code': 'VEHICLE_IN_USE', 'message': '가상 사용자 님이 12/19 09:30에 운행을 시작한 차량입니다'};
      backend.rejectStartStatus = 409;
      await openHome(tester);
      expect(find.text('00가1001 · 카니발'), findsOneWidget);
      await tester.tap(find.text('운행 시작'));
      await settle(tester, 400);
      await tester.tap(find.text('사진 찍기'));
      await settle(tester, 1500);
      expect(find.text('이미 사용 중인 차량입니다'), findsOneWidget);
      expect(find.text('가상 사용자 님이 12/19 09:30에 운행을 시작한 차량입니다'), findsOneWidget);
      await tester.tap(find.text('확인'));
      await settle(tester, 800);
      expect(find.text('이미 사용 중인 차량입니다'), findsNothing);
      expect(find.text('차량을 선택하세요'), findsOneWidget);
      expect(find.text('진행 중인 운행이 없습니다'), findsOneWidget);
      expect(dir.listSync(recursive: true).whereType<File>().where((f) => f.path.contains('/photos/')), isEmpty);
    });

    testWidgets('글자를 두 배로 키워도 넘치지 않고 버튼 쌍이 세로로 바뀐다', (tester) async {
      phone(
        tester,
        textScale: 2,
        logicalSize: const Size(393, 852),
        padding: const FakeViewPadding(top: 59 * 3, bottom: 34 * 3),
      );
      backend.seedTrip('t-1')['pending_upload_phases'] = ['DEPARTURE'];
      await openHome(tester, prefs: const {'vehicle_id': 'v-1', 'moving_trip_ids': ['t-1']});
      expect(tester.takeException(), isNull);
      expect(find.text('00가1001 · 카니발'), findsWidgets);

      final arriveCamRect = tester.getRect(find.ancestor(of: find.text('도착 사진 찍기'), matching: find.byType(FilledButton)));
      final arrivePickRect = tester.getRect(find.ancestor(of: find.text('도착 사진 선택'), matching: find.byType(FilledButton)));

      expect(arrivePickRect.top, greaterThanOrEqualTo(arriveCamRect.bottom));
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
      await tester.scrollUntilVisible(find.text('업무 문서번호'), 300, scrollable: find.byType(Scrollable).first);
      expect(find.text('업무 문서번호'), findsOneWidget);
      await tester.scrollUntilVisible(find.text('유류비'), 300, scrollable: find.byType(Scrollable).first);
      expect(find.text('유류비'), findsOneWidget);
      await tester.enterText(find.byType(TextField).at(find.byType(TextField).evaluate().length - 2), '24320');
      await settle(tester, 2000);
      expect(backend.bodies['PATCH /v1/trips/t-1/expense']!.single, {'version': 5, 'fuel_cost': 24320});
      await tester.scrollUntilVisible(find.text('이동거리가 0km입니다'), -300, scrollable: find.byType(Scrollable).first);
      expect(find.text('이동거리가 0km입니다'), findsOneWidget);
      expect(find.text('거리'), findsOneWidget);
      expect(find.text('-'), findsWidgets);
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

    testWidgets('영수증 판독이 끝나면 읽는 중이 사라지고 값과 카드 끝자리가 채워진다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1', status: 'COMPLETED', version: 5)..['ended_at'] = '2026-12-19T10:00:00+09:00';
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'RECOGNIZED', km: 25086);
      backend.addPhoto(trip, 'ARRIVAL', {'id': 'ph-2'}, status: 'RECOGNIZED', km: 25214);
      final refuel = <String, dynamic>{
        'id': 'rf-1', 'trip_id': 't-1', 'trip_version': 5, 'liters': null, 'amount': null, 'card_type': null, 'analysis_status': 'ANALYZING',
        'check_reason': null, 'ai_liters': null, 'ai_amount': null, 'ai_card_last4': null, 'suggested_card_type': null, 'receipt_url': null};
      (trip['refuels'] as List).add(refuel);
      await openDetail(tester, 't-1');
      await tester.scrollUntilVisible(find.text('영수증을 읽는 중'), 300, scrollable: find.byType(Scrollable).first);
      expect(find.text('영수증을 읽는 중'), findsOneWidget);

      // 서버가 판독을 끝내 liters·amount까지 채웠다. 주기적으로 다시 받아 화면이 바뀌어야 한다
      refuel
        ..['analysis_status'] = 'RECOGNIZED'
        ..['liters'] = 63.126
        ..['amount'] = 82000
        ..['ai_liters'] = 63.126
        ..['ai_amount'] = 82000
        ..['ai_card_last4'] = '7438';
      await settle(tester, 2000);
      expect(find.text('영수증을 읽는 중'), findsNothing);
      await tester.scrollUntilVisible(find.text('확인하고 저장'), 300, scrollable: find.byType(Scrollable).first);
      expect(find.text('카드 끝 7438'), findsOneWidget);
      expect(find.widgetWithText(TextField, '63.126'), findsOneWidget);
      expect(find.widgetWithText(TextField, '82000'), findsOneWidget);
    });

    testWidgets('도착 ODO를 입력해 저장돼도 운행 정보 화면에 머물고 거리와 경고가 갱신된다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1', status: 'COMPLETED')
        ..['origin'] = '본사'
        ..['destination'] = '판교'
        ..['departure_odo_km'] = 25086
        ..['ended_at'] = '2026-12-19T10:00:00+09:00';
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'RECOGNIZED', km: 25086);
      backend.addPhoto(trip, 'ARRIVAL', {'id': 'ph-2'}, status: 'NEEDS_CHECK');
      await tester.pumpWidget(ProviderScope(
        overrides: await overrides(),
        child: MaterialApp.router(theme: buildTheme(), routerConfig: GoRouter(initialLocation: '/trip', routes: [
          GoRoute(path: '/trip', builder: (_, _) => const Scaffold(body: Text('홈'))),
          GoRoute(path: '/trips/:id', builder: (_, s) => TripDetailScreen(tripId: s.pathParameters['id']!)),
        ]))));
      await settle(tester);
      final router = GoRouter.of(tester.element(find.text('홈')));
      unawaited(router.push('/trips/t-1'));
      await settle(tester);
      await tester.tap(find.text('직접 입력'));
      await settle(tester, 200);
      await tester.enterText(find.byType(TextField).first, '25150');
      await tester.pump();
      await tester.tap(find.widgetWithText(FilledButton, '저장'));
      await settle(tester, 1500);
      expect(find.text('운행 정보'), findsOneWidget);
      expect(find.text('홈'), findsNothing);
      expect(backend.bodies['PATCH /v1/trips/t-1']!.single['arrival_odo_km'], 25150);
      expect(find.text('25,150 km'), findsWidgets);
      expect(buttonOf(tester, '완료').onPressed, isNotNull);

      await tester.tap(find.widgetWithText(FilledButton, '완료'));
      await settle(tester, 1500);
      expect(find.text('운행 정보'), findsOneWidget);
      expect(find.text('홈'), findsNothing);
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

      final projectField = find.widgetWithText(InputDecorator, 'PRJ-99 기존 선택 프로젝트');
      await tester.scrollUntilVisible(projectField, 300, scrollable: find.byType(Scrollable).first);
      await tester.ensureVisible(projectField);
      await settle(tester, 200);
      await tester.tap(projectField);
      await settle(tester, 400);

      expect(backend.projectQueries, [null]);
      expect(find.text('번호나 이름을 2자 이상 입력하세요'), findsWidgets);
      expect(find.text('예: 시스템'), findsOneWidget);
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

    testWidgets('긴 프로젝트 이름은 입력칸과 선택 시트 모두 최대 2줄 말줄임으로 표시된다', (tester) async {
      phone(tester, logicalSize: const Size(393, 852));
      const longLabel = 'PRJ-LONG-01 아주 긴 테스트 프로젝트 이름 예시 첫째 구간 둘째 구간 셋째 구간';
      backend.projects = [
        {'id': 'p-long', 'code': 'PRJ-LONG-01', 'name': '아주 긴 테스트 프로젝트 이름 예시 첫째 구간 둘째 구간 셋째 구간', 'completed': false},
      ];
      final trip = backend.seedTrip('t-1', version: 1);
      trip['project'] = backend.projects.first;
      await openDetail(tester, 't-1');

      final fieldFinder = find.descendant(
        of: find.widgetWithText(InputDecorator, longLabel),
        matching: find.text(longLabel),
      );
      await tester.scrollUntilVisible(fieldFinder, 300, scrollable: find.byType(Scrollable).first);
      await tester.ensureVisible(fieldFinder);
      await settle(tester, 200);
      final fieldText = tester.widget<Text>(fieldFinder);
      expect(fieldText.maxLines, 2);
      expect(fieldText.overflow, TextOverflow.ellipsis);

      await tester.tap(fieldFinder);
      await settle(tester, 400);
      final sheetText = tester.widget<Text>(
        find.descendant(of: find.byType(BottomSheet), matching: find.text(longLabel)),
      );
      expect(sheetText.maxLines, 2);
      expect(sheetText.overflow, TextOverflow.ellipsis);
      expect(tester.takeException(), isNull);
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

    testWidgets('route_check가 null이면 지도 거리 줄을 숨기고 OK/FAILED/PENDING을 표시한다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1', status: 'COMPLETED')
        ..['ended_at'] = '2026-12-19T10:00:00+09:00'
        ..['route_check'] = null;
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'RECOGNIZED', km: 1000);
      backend.addPhoto(trip, 'ARRIVAL', {'id': 'ph-2'}, status: 'RECOGNIZED', km: 1012);
      await openDetail(tester, 't-1', key: const ValueKey('null'));
      expect(find.textContaining('지도 거리'), findsNothing);

      trip['route_check'] = {'status': 'PENDING', 'route_km': null, 'origin_label': null, 'destination_label': null, 'message': null};
      await openDetail(tester, 't-1', key: const ValueKey('pending'));
      await tester.scrollUntilVisible(find.text('지도 거리 확인 중'), 300, scrollable: find.byType(Scrollable).first);
      expect(find.text('지도 거리 확인 중'), findsOneWidget);

      // PENDING 동안 자동 새로고침되어 OK로 전환된다
      trip['route_check'] = {'status': 'OK', 'route_km': 12.3, 'origin_label': '출발', 'destination_label': '도착', 'message': null};
      await settle(tester, 1500);
      expect(find.text('지도 거리(편도) 12.3 km'), findsOneWidget);

      trip['route_check'] = {'status': 'FAILED', 'route_km': null, 'origin_label': null, 'destination_label': null, 'message': '주소를 찾지 못했습니다'};
      trip['issues'] = [{'code': 'ROUTE_DISTANCE_MISMATCH', 'severity': 'WARNING', 'message': '운행 거리가 지도 거리와 크게 다릅니다', 'details': {}}];
      await openDetail(tester, 't-1', key: const ValueKey('failed'));
      await tester.scrollUntilVisible(find.text('주소를 찾지 못했습니다'), 300, scrollable: find.byType(Scrollable).first);
      expect(find.text('주소를 찾지 못했습니다'), findsOneWidget);
      expect(find.text('운행 거리가 지도 거리와 크게 다릅니다'), findsOneWidget);
    });

    testWidgets('출발 사진만 있을 때 도착 버튼과 도착 패널이 없고 단계 표시가 보인다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1')
        ..['origin'] = '본사'
        ..['destination'] = '판교'
        ..['departure_odo_km'] = 25086;
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'RECOGNIZED', km: 25086);
      await openDetail(tester, 't-1');
      expect(find.text('출발 사진'), findsWidgets);
      expect(find.text('경로'), findsOneWidget);
      expect(find.text('이동'), findsOneWidget);
      expect(find.text('도착'), findsOneWidget);
      expect(find.text('이동 시작'), findsOneWidget);
      expect(find.text('도착 사진 찍기'), findsNothing);
      expect(find.text('도착 사진'), findsNothing);
      expect(buttonOf(tester, '이동 시작').onPressed, isNotNull);
    });

    testWidgets('출발 사진 판독 중이면 이동 시작이 비활성이다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1')
        ..['origin'] = '본사'
        ..['destination'] = '판교';
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'});
      await openDetail(tester, 't-1');
      expect(find.text('출발 사진을 읽는 중입니다'), findsOneWidget);
      expect(buttonOf(tester, '이동 시작').onPressed, isNull);
    });

    testWidgets('확인 필요 상태에서 직접 입력하고 출발지·목적지를 채우면 이동 시작이 활성된다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1');
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'NEEDS_CHECK', km: null);
      await openDetail(tester, 't-1');
      expect(find.text('출발 ODO를 입력하세요'), findsOneWidget);
      expect(buttonOf(tester, '이동 시작').onPressed, isNull);

      await tester.tap(find.text('직접 입력'));
      await settle(tester, 200);
      await tester.enterText(find.byType(TextField).first, '25100');
      await settle(tester, 200);
      expect(find.text('출발지와 목적지를 입력하세요'), findsOneWidget);
      expect(buttonOf(tester, '이동 시작').onPressed, isNull);

      await tester.scrollUntilVisible(find.text('목적지'), 300, scrollable: find.byType(Scrollable).first);
      final originField = find.descendant(
        of: find.ancestor(of: find.text('출발지'), matching: find.byType(Column)).first,
        matching: find.byType(TextField),
      );
      final destField = find.descendant(
        of: find.ancestor(of: find.text('목적지'), matching: find.byType(Column)).first,
        matching: find.byType(TextField),
      );
      await tester.enterText(originField, '본사');
      await tester.enterText(destField, '판교');
      await settle(tester, 1200);
      expect(find.text('출발지와 목적지를 입력하세요'), findsNothing);
      expect(buttonOf(tester, '이동 시작').onPressed, isNotNull);
    });

    testWidgets('이동 시작 뒤 도착 버튼이 나오고 다시 열어도 유지되며 출발 정보 수정으로 돌아간다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1', version: 2)
        ..['origin'] = '본사'
        ..['waypoints'] = ['강남']
        ..['destination'] = '판교'
        ..['departure_odo_km'] = 25086
        ..['route_check'] = {'status': 'OK', 'route_km': 18.5, 'origin_label': '본사', 'destination_label': '판교', 'message': null};
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'RECOGNIZED', km: 25086);
      await openDetail(tester, 't-1');

      await tester.tap(find.text('이동 시작'));
      await settle(tester, 600);
      expect(find.text('도착 사진 찍기'), findsOneWidget);
      expect(find.text('사진 선택'), findsOneWidget);
      expect(find.text('출발 정보 수정'), findsOneWidget);
      expect(find.text('본사 → 강남 → 판교'), findsOneWidget);
      expect(find.text('지도 거리(편도) 18.5 km'), findsOneWidget);
      expect(find.text('이동 시작'), findsNothing);

      // 앱을 다시 열어도 이동 단계가 유지된다
      await openDetail(tester, 't-1', key: const ValueKey('reopen'), resetPrefs: false);
      expect(find.text('도착 사진 찍기'), findsOneWidget);
      expect(find.text('본사 → 강남 → 판교'), findsOneWidget);

      // 출발 정보 수정으로 경로 단계로 돌아간다
      await tester.tap(find.text('출발 정보 수정'));
      await settle(tester, 400);
      expect(find.text('이동 시작'), findsOneWidget);
      expect(find.text('도착 사진 찍기'), findsNothing);
    });

    testWidgets('도착 단계에서 도착 ODO가 없으면 완료가 비활성이고 입력하면 활성된다', (tester) async {
      phone(tester);
      final trip = backend.seedTrip('t-1', status: 'COMPLETED')
        ..['origin'] = '본사'
        ..['destination'] = '판교'
        ..['departure_odo_km'] = 25086
        ..['ended_at'] = '2026-12-19T10:00:00+09:00';
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'RECOGNIZED', km: 25086);
      backend.addPhoto(trip, 'ARRIVAL', {'id': 'ph-2'}, status: 'QUEUED', km: null);
      await openDetail(tester, 't-1', key: const ValueKey('arr-reading'));
      expect(find.text('도착 사진을 읽는 중입니다'), findsOneWidget);
      expect(buttonOf(tester, '완료').onPressed, isNull);

      (trip['photos'] as List).last['analysis_status'] = 'NEEDS_CHECK';
      await openDetail(tester, 't-1', key: const ValueKey('arr-check'));
      expect(find.text('도착 ODO를 입력하세요'), findsOneWidget);
      expect(buttonOf(tester, '완료').onPressed, isNull);

      await tester.tap(find.text('직접 입력'));
      await settle(tester, 200);
      await tester.enterText(find.byType(TextField).first, '25150');
      await settle(tester, 1200);
      expect(buttonOf(tester, '완료').onPressed, isNotNull);
    });

    testWidgets('393x852와 글자 두 배에서 경로·이동·도착 단계 모두 넘치지 않는다', (tester) async {
      phone(
        tester,
        textScale: 2,
        logicalSize: const Size(393, 852),
        padding: const FakeViewPadding(top: 59 * 3, bottom: 34 * 3),
      );
      final trip = backend.seedTrip('t-1')
        ..['origin'] = '서울 강남구 테헤란로 본사'
        ..['waypoints'] = ['성남 분당구 정자동']
        ..['destination'] = '성남 분당구 판교역로 고객사'
        ..['departure_odo_km'] = 25086
        ..['route_check'] = {'status': 'OK', 'route_km': 18.5, 'origin_label': '본사', 'destination_label': '판교', 'message': null};
      backend.addPhoto(trip, 'DEPARTURE', {'id': 'ph-1'}, status: 'RECOGNIZED', km: 25086);

      // 경로 단계
      await openDetail(tester, 't-1', key: const ValueKey('scale-route'));
      expect(tester.takeException(), isNull);

      // 이동 단계
      await tester.tap(find.text('이동 시작'));
      await settle(tester, 600);
      expect(tester.takeException(), isNull);
      expect(find.text('도착 사진 찍기'), findsOneWidget);

      // 도착 단계
      trip['status'] = 'COMPLETED';
      trip['ended_at'] = '2026-12-19T10:00:00+09:00';
      backend.addPhoto(trip, 'ARRIVAL', {'id': 'ph-2'}, status: 'RECOGNIZED', km: 25105);
      trip['arrival_odo_km'] = 25105;
      await openDetail(tester, 't-1', key: const ValueKey('scale-arrival'));
      for (var i = 0; i < 6; i++) {
        await tester.drag(find.byType(Scrollable).first, const Offset(0, -600));
        await tester.pump();
      }
      expect(tester.takeException(), isNull);
    });

  void mockNetworkImages({Set<String> failingPaths = const {}}) {
    debugNetworkImageHttpClientProvider = () => _FakeImageHttpClient(failingPaths);
    addTearDown(() => debugNetworkImageHttpClientProvider = null);
  }

  testWidgets('Photo.fromJson은 crop_url 유무와 null을 모두 처리한다', (_) async {
      final base = {
        'id': 'ph-1',
        'phase': 'DEPARTURE',
        'is_current': true,
        'analysis_status': 'RECOGNIZED',
        'ai_value_km': 12345,
        'suggested_km': 12345,
        'captured_at': null,
        'uploaded_at': null,
        'url': 'https://img.test/orig.jpg',
      };
      expect(Photo.fromJson(base).cropUrl, isNull);
      expect(Photo.fromJson({...base, 'crop_url': null}).cropUrl, isNull);
      expect(Photo.fromJson({...base, 'crop_url': 'https://img.test/crop.jpg'}).cropUrl, 'https://img.test/crop.jpg');
    });

    testWidgets('crop_url이 있으면 잘린 사진과 전체 사진 보기가 나오고 원본을 확대해 볼 수 있다', (tester) async {
      mockNetworkImages();
      phone(tester);
      final trip = backend.seedTrip('t-1')..['departure_odo_km'] = 25086;
      backend.addPhoto(
        trip,
        'DEPARTURE',
        {'id': 'ph-1'},
        status: 'RECOGNIZED',
        km: 25086,
        url: 'https://img.test/full-1.png',
        cropUrl: 'https://img.test/crop-1.png',
      );
      await openDetail(tester, 't-1');

      expect(find.text('판독한 부분'), findsOneWidget);
      expect(find.text('전체 사진 보기'), findsOneWidget);
      final cropImage = tester.widget<Image>(find.byKey(const ValueKey('crop-https://img.test/crop-1.png')));
      expect(cropImage.fit, BoxFit.contain);
      final cropRect = tester.getRect(find.byKey(const ValueKey('crop-https://img.test/crop-1.png')));
      expect(cropRect.height, inInclusiveRange(96, 120));
      expect(find.text('25,086 km'), findsOneWidget);

      // 값을 직접 고쳐도 잘린 사진은 그대로 유지된다
      await tester.tap(find.text('수정'));
      await settle(tester, 200);
      await tester.enterText(find.byType(TextField).first, '25090');
      await settle(tester, 1200);
      expect(find.byKey(const ValueKey('crop-https://img.test/crop-1.png')), findsOneWidget);
      expect(find.text('판독한 부분'), findsOneWidget);

      // 전체 사진 보기를 누르면 InteractiveViewer로 원본을 보고 닫을 수 있다
      await tester.tap(find.text('전체 사진 보기'));
      await settle(tester, 500);
      expect(find.text('전체 사진'), findsOneWidget);
      expect(find.byType(InteractiveViewer), findsOneWidget);
      await tester.tap(find.descendant(of: find.byType(AppBar), matching: find.text('닫기')));
      await tester.pumpAndSettle();
      expect(find.byType(InteractiveViewer), findsNothing);
    });

    testWidgets('crop_url이 없으면 전체 사진을 보여 주고 판독한 부분 문구는 나오지 않는다', (tester) async {
      mockNetworkImages();
      phone(tester);
      final trip = backend.seedTrip('t-1')..['departure_odo_km'] = 25086;
      backend.addPhoto(
        trip,
        'DEPARTURE',
        {'id': 'ph-1'},
        status: 'RECOGNIZED',
        km: 25086,
        url: 'https://img.test/full-1.png',
        cropUrl: null,
      );
      await openDetail(tester, 't-1');

      expect(find.text('판독한 부분'), findsNothing);
      expect(find.text('전체 사진 보기'), findsNothing);
      final fullImage = tester.widget<Image>(find.byType(Image).first);
      expect(fullImage.fit, BoxFit.cover);
    });

    testWidgets('판독 중에는 찍은 사진을 보여 주다가 판독이 끝나 crop_url이 오면 잘린 사진으로 바뀐다', (tester) async {
      mockNetworkImages();
      phone(tester);
      final trip = backend.seedTrip('t-1');
      backend.addPhoto(
        trip,
        'DEPARTURE',
        {'id': 'ph-1'},
        status: 'ANALYZING',
        url: 'https://img.test/full-1.png',
        cropUrl: null,
      );
      await openDetail(tester, 't-1');

      expect(find.text('읽는 중'), findsOneWidget);
      expect(find.text('판독한 부분'), findsNothing);
      expect(find.text('전체 사진 보기'), findsNothing);

      (trip['photos'] as List).first['analysis_status'] = 'RECOGNIZED';
      (trip['photos'] as List).first['ai_value_km'] = 25086;
      (trip['photos'] as List).first['crop_url'] = 'https://img.test/crop-1.png';
      trip['departure_odo_km'] = 25086;
      await settle(tester, 1500);

      expect(find.text('25,086 km'), findsOneWidget);
      expect(find.text('판독한 부분'), findsOneWidget);
      expect(find.text('전체 사진 보기'), findsOneWidget);
      expect(find.byKey(const ValueKey('crop-https://img.test/crop-1.png')), findsOneWidget);
    });

    testWidgets('잘린 사진을 불러오지 못하면 전체 사진으로 되돌리고 다시 찍으면 이전 잘린 사진이 남지 않는다', (tester) async {
      mockNetworkImages(failingPaths: {'/broken-crop.png'});
      phone(tester);
      final trip = backend.seedTrip('t-1')..['departure_odo_km'] = 25086;
      backend.addPhoto(
        trip,
        'DEPARTURE',
        {'id': 'ph-1'},
        status: 'RECOGNIZED',
        km: 25086,
        url: 'https://img.test/full-1.png',
        cropUrl: 'https://img.test/broken-crop.png',
      );
      await openDetail(tester, 't-1', key: const ValueKey('broken-crop'));
      await settle(tester, 300);

      expect(find.text('판독한 부분'), findsNothing);
      expect(find.text('전체 사진 보기'), findsNothing);
      expect(tester.widget<Image>(find.byType(Image).first).fit, BoxFit.cover);

      // 정상 crop 상태에서 다시 찍기하면 이전 잘린 사진이 사라진다
      (trip['photos'] as List).first['crop_url'] = 'https://img.test/crop-1.png';
      await openDetail(tester, 't-1', key: const ValueKey('retake-crop'));
      expect(find.text('판독한 부분'), findsOneWidget);

      picker.next = photoFile();
      backend.offline = true;
      await tester.tap(find.text('다시 찍기'));
      await settle(tester, 400);
      expect(find.text('판독한 부분'), findsNothing);
      expect(find.text('전체 사진 보기'), findsNothing);
    });

    testWidgets('확인된 기록과 글자 두 배에서도 잘린 사진과 전체 사진 보기가 넘치지 않는다', (tester) async {
      mockNetworkImages();
      phone(
        tester,
        textScale: 2,
        logicalSize: const Size(393, 852),
        padding: const FakeViewPadding(top: 59 * 3, bottom: 34 * 3),
      );
      final trip = backend.seedTrip('t-1', status: 'COMPLETED')
        ..['review_status'] = 'CONFIRMED'
        ..['departure_odo_km'] = 25086
        ..['arrival_odo_km'] = 25120
        ..['distance_km'] = 34
        ..['ended_at'] = '2026-12-19T10:00:00+09:00';
      backend.addPhoto(
        trip,
        'DEPARTURE',
        {'id': 'ph-1'},
        status: 'RECOGNIZED',
        km: 25086,
        url: 'https://img.test/full-1.png',
        cropUrl: 'https://img.test/crop-1.png',
      );
      backend.addPhoto(
        trip,
        'ARRIVAL',
        {'id': 'ph-2'},
        status: 'RECOGNIZED',
        km: 25120,
        url: 'https://img.test/full-2.png',
        cropUrl: 'https://img.test/crop-2.png',
      );
      await openDetail(tester, 't-1');
      expect(find.text('확인된 기록'), findsOneWidget);
      expect(find.text('판독한 부분'), findsWidgets);
      expect(find.text('전체 사진 보기'), findsWidgets);

      for (var i = 0; i < 6; i++) {
        await tester.drag(find.byType(Scrollable).first, const Offset(0, -600));
        await tester.pump();
      }
      expect(tester.takeException(), isNull);
    });
  });
}
