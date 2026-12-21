import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'api.dart';
import 'models.dart';
import 'session.dart';

final vehiclesProvider = FutureProvider<List<Vehicle>>((ref) async {
  final rows = await ref.watch(apiProvider).get('/v1/vehicles') as List;
  return [for (final row in rows) Vehicle.fromJson(row as Json)];
});

/// 사용자가 고른 차량 id. 다음 실행 때도 같은 차량이 미리 골라져 있다.
class SelectedVehicle extends Notifier<String?> {
  static const _key = 'vehicle_id';
  @override
  String? build() {
    ref.watch(sessionProvider.select((session) => session?.employeeId));
    return ref.read(preferencesProvider).getString(_key);
  }
  Future<void> select(String id) async {
    await ref.read(preferencesProvider).setString(_key, id);
    state = id;
  }
  Future<void> clear() async {
    await ref.read(preferencesProvider).remove(_key);
    state = null;
  }
}

final selectedVehicleProvider = NotifierProvider<SelectedVehicle, String?>(SelectedVehicle.new);
