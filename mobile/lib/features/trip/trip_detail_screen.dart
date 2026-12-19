import 'package:material_ui/material_ui.dart';

class TripDetailScreen extends StatelessWidget {
  const TripDetailScreen({super.key, required this.tripId});
  final String tripId;

  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: const Text('운행 정보')));
}
