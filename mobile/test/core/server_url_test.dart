import 'package:bizdrive/core/api.dart';
import 'package:bizdrive/core/session.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  group('normalizeServerUrl', () {
    test('IP만 입력하면 http://와 :8000을 붙인다', () {
      expect(normalizeServerUrl('192.168.0.10'), 'http://192.168.0.10:8000');
      expect(normalizeServerUrl('  192.168.0.10/  '), 'http://192.168.0.10:8000');
    });

    test('호스트명만 입력하면 http://와 :8000을 붙인다', () {
      expect(normalizeServerUrl('my-server.local'), 'http://my-server.local:8000');
    });

    test('포트를 지정하면 그대로 유지한다', () {
      expect(normalizeServerUrl('192.168.0.10:9000'), 'http://192.168.0.10:9000');
      expect(normalizeServerUrl('http://192.168.0.10:9000/'), 'http://192.168.0.10:9000');
    });

    test('스킴이 있는 주소는 스킴과 포트를 유지하고 끝 슬래시를 제거한다', () {
      expect(normalizeServerUrl('http://192.168.0.10:8000/'), 'http://192.168.0.10:8000');
      expect(normalizeServerUrl('https://api.example.com/'), 'https://api.example.com');
    });

    test('빈 문자열이면 기본값(apiUrl)을 돌려준다', () {
      expect(normalizeServerUrl(''), apiUrl);
      expect(normalizeServerUrl('   '), apiUrl);
    });
  });

  group('ServerUrlController', () {
    test('저장·재시작 복원·기본값 초기화가 동작한다', () async {
      SharedPreferences.setMockInitialValues({});
      final prefs = await SharedPreferences.getInstance();

      final container1 = ProviderContainer(
        overrides: [preferencesProvider.overrideWithValue(prefs)],
      );
      addTearDown(container1.dispose);

      expect(container1.read(serverUrlProvider), apiUrl);

      await container1.read(serverUrlProvider.notifier).save('192.168.0.10');
      expect(container1.read(serverUrlProvider), 'http://192.168.0.10:8000');
      expect(container1.read(apiProvider).baseUrl, 'http://192.168.0.10:8000');
      expect(prefs.getString('server_url'), 'http://192.168.0.10:8000');

      // 앱 재시작 시 저장된 값 복원
      final container2 = ProviderContainer(
        overrides: [preferencesProvider.overrideWithValue(prefs)],
      );
      addTearDown(container2.dispose);
      expect(container2.read(serverUrlProvider), 'http://192.168.0.10:8000');

      // 기본값으로 되돌리기
      await container2.read(serverUrlProvider.notifier).reset();
      expect(container2.read(serverUrlProvider), apiUrl);
      expect(prefs.getString('server_url'), isNull);
    });
  });
}
