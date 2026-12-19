import 'package:intl/intl.dart';

final _number = NumberFormat.decimalPattern('ko_KR');
String formatKm(int? value) => value == null ? '-' : '${_number.format(value)} km';
String formatWon(int? value) => value == null ? '-' : '${_number.format(value)}원';
String formatDateTime(DateTime? value) => value == null ? '-' : DateFormat('MM/dd HH:mm').format(value);
String formatDay(DateTime value) => DateFormat('yyyy-MM-dd').format(value);
/// 오프셋이 붙은 RFC 3339
String toIso(DateTime value) => value.toUtc().toIso8601String();
