import 'api.dart';

DateTime? _time(Object? v) => v == null ? null : DateTime.parse(v as String).toLocal();

class Vehicle {
  Vehicle.fromJson(Json j)
    : id = j['id'] as String, kind = j['kind'] as String, plateNo = j['plate_no'] as String, model = j['model'] as String,
      currentOdoKm = j['current_odo_km'] as int?;
  final String id, kind, plateNo, model;
  final int? currentOdoKm;
  bool get isPersonal => kind == 'PERSONAL';
}

class Employee {
  Employee.fromJson(Json j) : id = j['id'] as String, name = j['name'] as String, department = j['department'] as String;
  final String id, name, department;
}

class Project {
  Project.fromJson(Json j)
    : id = j['id'] as String, code = j['code'] as String, name = j['name'] as String,
      completed = j['completed'] as bool? ?? false;
  final String id, code, name;
  final bool completed;
  Json toJson() => {'id': id, 'code': code, 'name': name, 'completed': completed};
}

class ExpenseCategory {
  ExpenseCategory.fromJson(Json j)
    : account = j['account'] as String,
      subAccounts = (j['sub_accounts'] as List?)?.cast<String>() ?? const [];
  final String account;
  final List<String> subAccounts;
}

class Issue {
  Issue.fromJson(Json j) : code = j['code'] as String, severity = j['severity'] as String, message = j['message'] as String;
  final String code, severity, message;
}

class Photo {
  Photo.fromJson(Json j)
    : id = j['id'] as String, phase = j['phase'] as String, isCurrent = j['is_current'] as bool,
      status = j['analysis_status'] as String, aiValueKm = j['ai_value_km'] as int?, suggestedKm = j['suggested_km'] as int?,
      capturedAt = _time(j['captured_at']), uploadedAt = _time(j['uploaded_at']), url = j['url'] as String?;
  final String id, phase, status;
  final bool isCurrent;
  final int? aiValueKm, suggestedKm;
  final DateTime? capturedAt, uploadedAt;
  final String? url;
  bool get isReading => status == 'QUEUED' || status == 'ANALYZING';
}

class Refuel {
  Refuel.fromJson(Json j)
    : id = j['id'] as String, liters = (j['liters'] as num?)?.toDouble(), amount = j['amount'] as int?, cardType = j['card_type'] as String?,
      status = j['analysis_status'] as String?, aiLiters = (j['ai_liters'] as num?)?.toDouble(), aiAmount = j['ai_amount'] as int?,
      suggestedCardType = j['suggested_card_type'] as String?, receiptUrl = j['receipt_url'] as String?;
  final String id;
  final double? liters, aiLiters;
  final int? amount, aiAmount;
  final String? cardType, status, suggestedCardType, receiptUrl;
}

/// 목록(Trip)과 상세(TripDetail)를 함께 쓴다. 목록이면 photos와 refuels가 비어 있다.
class Trip {
  Trip.fromJson(Json j)
    : id = j['id'] as String, vehicle = Vehicle.fromJson(j['vehicle'] as Json), status = j['status'] as String,
      origin = j['origin'] as String?, destination = j['destination'] as String?, waypoints = (j['waypoints'] as List).cast<String>(),
      project = j['project'] == null ? null : Project.fromJson(j['project'] as Json), documentNo = j['document_no'] as String?,
      startedAt = _time(j['started_at'])!, endedAt = _time(j['ended_at']), departureOdoKm = j['departure_odo_km'] as int?,
      arrivalOdoKm = j['arrival_odo_km'] as int?, distanceKm = j['distance_km'] as int?, reviewStatus = j['review_status'] as String,
      pendingUploadPhases = (j['pending_upload_phases'] as List).cast<String>(), missingFields = (j['missing_fields'] as List).cast<String>(),
      issues = [for (final i in j['issues'] as List) Issue.fromJson(i as Json)], expense = j['expense'] as Json?,
      photos = [for (final p in (j['photos'] as List?) ?? const []) Photo.fromJson(p as Json)],
      refuels = [for (final r in (j['refuels'] as List?) ?? const []) Refuel.fromJson(r as Json)], version = j['version'] as int;
  final String id, status, reviewStatus;
  final Vehicle vehicle;
  final String? origin, destination, documentNo;
  final List<String> waypoints, pendingUploadPhases, missingFields;
  final Project? project;
  final DateTime startedAt;
  final DateTime? endedAt;
  final int? departureOdoKm, arrivalOdoKm, distanceKm;
  final List<Issue> issues;
  final Json? expense;
  final List<Photo> photos;
  final List<Refuel> refuels;
  final int version;
  bool get inProgress => status == 'IN_PROGRESS';
  bool get confirmed => reviewStatus == 'CONFIRMED';
  Photo? photo(String phase) => photos.where((p) => p.isCurrent && p.phase == phase).firstOrNull;
}

class Reservation {
  Reservation.fromJson(Json j)
    : id = j['id'] as String, vehicle = Vehicle.fromJson(j['vehicle'] as Json), employee = Employee.fromJson(j['employee'] as Json),
      startsAt = _time(j['starts_at'])!, endsAt = _time(j['ends_at'])!, purpose = j['purpose'] as String?, status = j['status'] as String,
      version = j['version'] as int;
  final String id, status;
  final Vehicle vehicle;
  final Employee employee;
  final DateTime startsAt, endsAt;
  final String? purpose;
  final int version;
}
