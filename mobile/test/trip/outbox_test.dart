import 'dart:convert';
import 'dart:io';

import 'package:bizdrive/core/models.dart';
import 'package:bizdrive/core/session.dart';
import 'package:bizdrive/features/trip/outbox.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_backend.dart';

void main() {
  late Directory dir;
  late Directory source;
  late FakeBackend backend;
  late ProviderContainer container;
  var photoCount = 0;

  String photo() {
    final file = File('${source.path}/p${photoCount++}.jpg')..writeAsBytesSync(List.generate(64, (i) => i + photoCount));
    return file.path;
  }

  Future<ProviderContainer> open() async {
    final c = ProviderContainer(overrides: await testOverrides(backend, dir));
    addTearDown(c.dispose);
    await c.read(outboxProvider.notifier).ready;
    return c;
  }

  OutboxController outbox() => container.read(outboxProvider.notifier);
  OutboxData data() => container.read(outboxProvider);
  Vehicle vehicle() => Vehicle.fromJson(vehicleJson);

  setUp(() async {
    dir = Directory.systemTemp.createTempSync('outbox_test_');
    source = Directory.systemTemp.createTempSync('outbox_src_');
    backend = FakeBackend();
    container = await open();
    addTearDown(() {
      dir.deleteSync(recursive: true);
      source.deleteSync(recursive: true);
    });
  });

  test('오프라인에서 쌓은 요청을 연결되면 만든 순서대로 보낸다', () async {
    backend.offline = true;
    final id = await outbox().enqueueStart(vehicle: vehicle(), sourcePath: photo());
    await outbox().enqueueUpdate(id, {'origin': '본사'});
    await outbox().enqueueUpdate(id, {'destination': '판교'});
    await outbox().enqueuePhoto(tripId: id, phase: 'ARRIVAL', sourcePath: photo());
    await outbox().enqueueUpdate(id, {'arrival_odo_km': 25214});
    await outbox().drain();

    expect(backend.calls, isEmpty);
    // 연속 입력은 하나로 합쳐지고, 도착 사진 뒤의 입력은 따로 남는다
    expect(data().items.map((i) => i.kind), [OutboxKind.start, OutboxKind.update, OutboxKind.finish, OutboxKind.update]);
    expect(data().items.map((i) => i.baseVersion), [null, 1, 2, 3]);
    expect(File('${dir.path}/queue.json').existsSync(), isTrue);

    backend.offline = false;
    await outbox().drain();

    expect(backend.calls, [
      'POST /v1/trips', 'PATCH /v1/trips/$id', 'POST /v1/trips/$id/arrival', 'PATCH /v1/trips/$id']);
    expect(backend.puts.length, 2);
    expect(data().items, isEmpty);
    final trip = backend.trips[id]!;
    expect(trip['version'], 4);
    expect(trip['origin'], '본사');
    expect(trip['destination'], '판교');
    expect(trip['arrival_odo_km'], 25214);
    expect(trip['status'], 'COMPLETED');
    expect(Directory('${dir.path}/photos').listSync(), isEmpty);
  });

  test('로그아웃 및 다른 사용자 로그인 시 대기열이 분리되고 원래 사용자가 이어 보낸다', () async {
    backend.offline = true;
    final id = await outbox().enqueueStart(vehicle: vehicle(), sourcePath: photo());
    await outbox().drain();
    await container.read(sessionProvider.notifier).clear();
    expect(data().items, isEmpty);
    expect(outbox().hasPendingRecords, isTrue);

    final prefs = container.read(preferencesProvider);
    final other = sessionJson();
    (other['employee'] as Map)['id'] = 'e-2';
    await prefs.setString('session', jsonEncode(other));
    container.invalidate(sessionProvider);
    container.read(sessionProvider);
    await outbox().drain();
    expect(data().items, isEmpty);
    expect(outbox().hasPendingRecords, isTrue);
    backend.offline = false;
    await outbox().drain();
    expect(backend.calls, isEmpty);

    await prefs.setString('session', jsonEncode(sessionJson()));
    container.invalidate(sessionProvider);
    container.read(sessionProvider);
    await outbox().drain();
    expect(backend.trips.containsKey(id), isTrue);
    expect(outbox().hasPendingRecords, isFalse);
  });

  test('응답이 유실돼도 3 → 4 → 5 순서가 이어진다', () async {
    backend.seedTrip('t-1', version: 3);
    backend.dropNextResponse = true;
    await outbox().enqueueUpdate('t-1', {'origin': '본사'}, serverVersion: 3);
    await outbox().enqueuePhoto(tripId: 't-1', phase: 'ARRIVAL', sourcePath: photo(), serverVersion: 3);
    await outbox().enqueueUpdate('t-1', {'destination': '판교'}, serverVersion: 3);
    expect(data().items.map((i) => i.baseVersion), [3, 4, 5]);

    await outbox().drain();
    // 서버는 적용했지만 응답을 받지 못했다
    expect(backend.trips['t-1']!['version'], 4);
    expect(data().items.length, 3);

    await outbox().drain();
    expect(data().items, isEmpty);
    final trip = backend.trips['t-1']!;
    expect(trip['version'], 6);
    expect(trip['origin'], '본사');
    expect(trip['destination'], '판교');
    expect(backend.bodies['PATCH /v1/trips/t-1']!.map((b) => b['version']), [3, 3, 5]);
    expect(backend.bodies['POST /v1/trips/t-1/arrival']!.single['version'], 4);
  });

  test('응답이 유실된 사이 다른 사람이 고쳤으면 원본만 올리고 남은 입력은 비교로 보낸다', () async {
    backend.seedTrip('t-2', version: 3);
    await outbox().enqueuePhoto(tripId: 't-2', phase: 'ARRIVAL', sourcePath: photo(), serverVersion: 3);
    await outbox().enqueueUpdate('t-2', {'destination': '판교'}, serverVersion: 3);
    backend.dropNextResponse = true;
    await outbox().drain();
    expect(backend.trips['t-2']!['version'], 4);
    backend.trips['t-2']!['version'] = 5; // 다른 사람의 수정

    await outbox().drain();

    expect(backend.puts, hasLength(1)); // 원본은 올렸다
    expect(backend.calls.where((c) => c.startsWith('PATCH')), isEmpty);
    expect(data().items.single.kind, OutboxKind.update);
    expect(data().items.single.status, OutboxStatus.conflict);

    // 최신 값 위에 내 입력을 다시 얹는다
    outbox().resolveConflict(data().items.single.id, mine: {'destination'}, serverVersion: 5);
    await outbox().drain();
    expect(data().items, isEmpty);
    expect(backend.trips['t-2']!['destination'], '판교');
    expect(backend.trips['t-2']!['version'], 6);
  });

  test('다른 사람이 먼저 고친 입력은 409 뒤 비교 항목으로 남는다', () async {
    backend.seedTrip('t-3', version: 2);
    await outbox().enqueueUpdate('t-3', {'destination': '판교'}, serverVersion: 2);
    backend.offline = true;
    await outbox().drain();
    backend.offline = false;
    backend.trips['t-3']!
      ..['destination'] = '분당'
      ..['version'] = 3;

    await outbox().drain();

    final item = data().items.single;
    expect(item.status, OutboxStatus.conflict);
    expect(backend.trips['t-3']!['destination'], '분당');

    outbox().resolveConflict(item.id, mine: {}, serverVersion: 3); // 최신 값을 고르면 내 입력은 버린다
    expect(data().items, isEmpty);
  });

  test('업로드 주소가 만료되면 같은 등록 요청을 다시 보내 새 주소를 받는다', () async {
    backend.expiredPuts = 1;
    final id = await outbox().enqueueStart(vehicle: vehicle(), sourcePath: photo());
    await outbox().drain();

    expect(backend.calls.where((c) => c == 'POST /v1/trips'), hasLength(2));
    expect(backend.puts, hasLength(2));
    expect(data().items, isEmpty);
    expect(backend.trips[id], isNotNull);
  });

  test('앱을 다시 켜면 남은 항목을 이어서 보낸다', () async {
    backend.offline = true;
    final id = await outbox().enqueueStart(vehicle: vehicle(), sourcePath: photo());
    await outbox().enqueueUpdate(id, {'origin': '본사'});
    await outbox().drain();
    expect(data().items, hasLength(2));
    container.dispose();

    backend.offline = false;
    final reopened = await open();
    await reopened.read(outboxProvider.notifier).drain();

    expect(reopened.read(outboxProvider).items, isEmpty);
    expect(backend.trips[id]!['origin'], '본사');
    expect(backend.trips[id]!['version'], 2);
  });

  test('운행 id는 재시도에도 같다', () async {
    backend.offline = true;
    final id = await outbox().enqueueStart(vehicle: vehicle(), sourcePath: photo());
    await outbox().drain();
    backend.offline = false;
    backend.dropNextResponse = true;
    await outbox().drain(); // 서버는 만들었지만 응답을 못 받음
    expect(backend.trips, hasLength(1));
    await outbox().drain();
    expect(backend.trips.keys, [id]);
    expect(data().items, isEmpty);
  });

  test('서버가 거절한 항목은 이유와 함께 남고 뒤따르는 요청은 보내지 않는다', () async {
    backend.rejectStart = {'code': 'VALIDATION', 'message': '차량을 찾을 수 없습니다'};
    final id = await outbox().enqueueStart(vehicle: vehicle(), sourcePath: photo());
    await outbox().enqueueUpdate(id, {'origin': '본사'});
    await outbox().drain();

    expect(data().items, hasLength(2));
    expect(data().items.first.status, OutboxStatus.rejected);
    expect(data().items.first.error, '차량을 찾을 수 없습니다');
    expect(backend.calls, ['POST /v1/trips']);
    expect(File(data().items.first.photo!.path).existsSync(), isTrue);

    // 사용자가 지우면 뒤 요청도 막히지 않는다
    outbox().discard(data().items.first.id);
    expect(data().items.single.kind, OutboxKind.update);
    await outbox().drain();
  });

  test('아직 보내지 않은 도착 사진은 새 사진으로 바꿔 끼운다', () async {
    backend.offline = true;
    final id = await outbox().enqueueStart(vehicle: vehicle(), sourcePath: photo());
    await outbox().drain();
    await outbox().enqueuePhoto(tripId: id, phase: 'ARRIVAL', sourcePath: photo());
    final first = data().items.last.photo!.id;
    await outbox().enqueuePhoto(tripId: id, phase: 'ARRIVAL', sourcePath: photo());
    expect(data().items.where((i) => i.kind == OutboxKind.finish), hasLength(1));
    expect(data().items.last.photo!.id, isNot(first));
    await outbox().drain();
    expect(Directory('${dir.path}/photos').listSync(), hasLength(2));
  });

  test('요청에 원본 크기와 SHA-256을 싣는다', () async {
    final path = photo();
    final id = await outbox().enqueueStart(vehicle: vehicle(), sourcePath: path);
    await outbox().drain();
    final sent = backend.bodies['POST /v1/trips']!.single;
    expect(sent['id'], id);
    expect(sent['photo']['size'], 64);
    expect(sent['photo']['sha256'], hasLength(64));
    expect(sent['photo']['content_type'], 'image/jpeg');
    expect(jsonEncode(sent), isNot(contains('path')));
  });

  test('15MB를 넘는 사진은 받지 않는다', () async {
    final big = File('${source.path}/big.jpg')..writeAsBytesSync(List.filled(maxPhotoBytes + 1, 1));
    await expectLater(outbox().enqueueStart(vehicle: vehicle(), sourcePath: big.path), throwsA(isA<PhotoRejected>()));
    expect(data().items, isEmpty);
  });

  test('오프라인에서 저장한 비용 계정과 세부계정을 재시작 후 함께 보낸다', () async {
    backend.seedTrip('t-exp', vehicle: personalVehicleJson, status: 'COMPLETED', version: 2);
    backend.offline = true;
    await outbox().enqueueExpense(
      't-exp',
      {'account': '여비교통비', 'sub_account': '출장비', 'fuel_cost': 15000},
      serverVersion: 2,
    );
    await outbox().enqueueExpense(
      't-exp',
      {'account': '소모품비', 'sub_account': null, 'toll': 3200},
      serverVersion: 2,
    );
    await outbox().drain();
    expect(backend.calls, isEmpty);

    // 앱을 다시 열어 대기열에서 복원
    await outbox().drain();
    container.dispose();
    container = await open();
    expect(data().pendingExpense('t-exp'), {
      'account': '소모품비',
      'sub_account': null,
      'fuel_cost': 15000,
      'toll': 3200,
    });

    backend.offline = false;
    await outbox().drain();
    expect(backend.trips['t-exp']!['expense'], {
      'account': '소모품비',
      'sub_account': null,
      'fuel_cost': 15000,
      'toll': 3200,
    });
    expect(data().items, isEmpty);
    expect(tripFieldLabels['account'], '비용 계정');
    expect(tripFieldLabels['sub_account'], '세부계정');
  });
}
