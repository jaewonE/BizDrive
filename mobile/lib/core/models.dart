import 'api.dart';
import 'format.dart';

DateTime? _time(Object? v) => v == null ? null : DateTime.parse(v as String).toLocal();

/// 요청자 기준 차량 사용 상태. IN_USE는 운행 중(본인 운행 포함), RESERVED는 남의 예약이 진행 중이거나 곧 시작함.
class VehicleUsage {
  VehicleUsage.fromJson(Json j)
    : state = j['state'] as String, employeeName = j['employee_name'] as String,
      startsAt = DateTime.parse(j['starts_at'] as String).toLocal(),
      endsAt = j['ends_at'] == null ? null : DateTime.parse(j['ends_at'] as String).toLocal();
  final String state, employeeName;
  final DateTime startsAt;
  final DateTime? endsAt;
  bool get inUse => state == 'IN_USE';
  String get label => inUse
      ? '운행 중 · $employeeName · ${formatHm(startsAt)} 출발'
      : '예약 · $employeeName · ${formatHm(startsAt)}~${formatHm(endsAt ?? startsAt)}';
}

class Vehicle {
  Vehicle.fromJson(Json j)
    : id = j['id'] as String, kind = j['kind'] as String, plateNo = j['plate_no'] as String, model = j['model'] as String,
      currentOdoKm = j['current_odo_km'] as int?,
      usage = j['usage'] == null ? null : VehicleUsage.fromJson(j['usage'] as Json);
  final String id, kind, plateNo, model;
  final int? currentOdoKm;
  final VehicleUsage? usage;
  bool get isPersonal => kind == 'PERSONAL';
  /// 지금 고를 수 없는 차량
  bool get blocked => usage != null;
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

class RouteCheck {
  RouteCheck.fromJson(Json j)
    : status = j['status'] as String,
      routeKm = (j['route_km'] as num?)?.toDouble(),
      originLabel = j['origin_label'] as String?,
      destinationLabel = j['destination_label'] as String?,
      message = j['message'] as String?;
  final String status;
  final double? routeKm;
  final String? originLabel, destinationLabel, message;
  bool get isPending => status == 'PENDING';
  bool get isOk => status == 'OK';
  bool get isFailed => status == 'FAILED';
}

class Issue {
  Issue.fromJson(Json j) : code = j['code'] as String, severity = j['severity'] as String, message = j['message'] as String;
  final String code, severity, message;
}

class Photo {
  Photo.fromJson(Json j)
    : id = j['id'] as String, phase = j['phase'] as String, isCurrent = j['is_current'] as bool,
      status = j['analysis_status'] as String, aiValueKm = j['ai_value_km'] as int?, suggestedKm = j['suggested_km'] as int?,
      capturedAt = _time(j['captured_at']), uploadedAt = _time(j['uploaded_at']),
      url = j['url'] as String?, cropUrl = j['crop_url'] as String?;
  final String id, phase, status;
  final bool isCurrent;
  final int? aiValueKm, suggestedKm;
  final DateTime? capturedAt, uploadedAt;
  final String? url, cropUrl;
  bool get isReading => status == 'QUEUED' || status == 'ANALYZING';
}

class Refuel {
  Refuel.fromJson(Json j)
    : id = j['id'] as String, liters = (j['liters'] as num?)?.toDouble(), amount = j['amount'] as int?, cardType = j['card_type'] as String?,
      status = j['analysis_status'] as String?, aiLiters = (j['ai_liters'] as num?)?.toDouble(), aiAmount = j['ai_amount'] as int?,
      aiCardLast4 = j['ai_card_last4'] as String?, suggestedCardType = j['suggested_card_type'] as String?, receiptUrl = j['receipt_url'] as String?;
  final String id;
  final double? liters, aiLiters;
  final int? amount, aiAmount;
  final String? cardType, status, suggestedCardType, receiptUrl, aiCardLast4;
  bool get isReading => status == 'AWAITING_UPLOAD' || status == 'QUEUED' || status == 'ANALYZING';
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
      refuels = [for (final r in (j['refuels'] as List?) ?? const []) Refuel.fromJson(r as Json)],
      routeCheck = j['route_check'] == null ? null : RouteCheck.fromJson(j['route_check'] as Json),
      version = j['version'] as int;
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
  final RouteCheck? routeCheck;
  final int version;
  bool get inProgress => status == 'IN_PROGRESS';
  bool get confirmed => reviewStatus == 'CONFIRMED';
  Photo? photo(String phase) => photos.where((p) => p.isCurrent && p.phase == phase).firstOrNull;
}

class Reservation {
  Reservation.fromJson(Json j)
    : id = j['id'] as String, vehicle = Vehicle.fromJson(j['vehicle'] as Json), employee = Employee.fromJson(j['employee'] as Json),
      startsAt = _time(j['starts_at'])!, endsAt = _time(j['ends_at'])!, purpose = j['purpose'] as String?, status = j['status'] as String,
      version = j['version'] as int, useState = j['use_state'] as String?;
  final String id, status;
  final Vehicle vehicle;
  final Employee employee;
  final DateTime startsAt, endsAt;
  final String? purpose;
  final int version;
  /// 시작했는데 예약자가 출발하지 않았으면 WAITING, 끝날 때까지 출발하지 않았으면 UNUSED
  final String? useState;
}
