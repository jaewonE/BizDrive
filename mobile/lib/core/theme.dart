import 'package:material_ui/material_ui.dart';

/// docs/02-design-guide.md의 값. 이 표 밖의 색을 쓰지 않는다.
abstract final class AppColors {
  static const brand = Color(0xFF003B90);
  static const brandHover = Color(0xFF002B6B);
  static const accent = Color(0xFF2F6FE0);
  static const blue100 = Color(0xFFE1EAFB);
  static const blue200 = Color(0xFFBFD3F6);
  static const blue300 = Color(0xFF6E96E3);
  static const page = Color(0xFFEDF1F6);
  static const soft = Color(0xFFF5F8FE);
  static const title = Color(0xFF0B1F4D);
  static const body = Color(0xFF334155);
  static const muted = Color(0xFF526174);
  static const danger = Color(0xFFDC2626);
  static const successBg = Color(0xFFDCFCE7), successFg = Color(0xFF116530);
  static const infoBg = Color(0xFFDBEAFE), infoFg = Color(0xFF003B90);
  static const warningBg = Color(0xFFFEF3C7), warningFg = Color(0xFF8A4009);
  static const dangerBg = Color(0xFFFEE2E2), dangerFg = Color(0xFF9F1239);
}

abstract final class AppText {
  static const page = TextStyle(fontSize: 30, height: 38 / 30, fontWeight: FontWeight.w600, letterSpacing: -0.6, color: AppColors.title);
  static const section = TextStyle(fontSize: 20, height: 28 / 20, fontWeight: FontWeight.w600, letterSpacing: -0.4, color: AppColors.title);
  static const subtitle = TextStyle(fontSize: 18, height: 26 / 18, fontWeight: FontWeight.w600, letterSpacing: -0.36, color: AppColors.title);
  static const body = TextStyle(fontSize: 18, height: 28 / 18, color: AppColors.body);
  static const label = TextStyle(fontSize: 16, height: 24 / 16, fontWeight: FontWeight.w500, color: AppColors.title);
  static const control = TextStyle(fontSize: 14, height: 20 / 14, color: AppColors.muted);
  static const button = TextStyle(fontSize: 16, height: 24 / 16, fontWeight: FontWeight.w600);
  static const metric = TextStyle(fontSize: 30, height: 36 / 30, fontWeight: FontWeight.w600, color: AppColors.title, fontFeatures: [FontFeature.tabularFigures()]);
}

/// 화면 좌우 여백 20, 섹션 간격 24, 내용 최대 폭 720
const pagePadding = 20.0, sectionGap = 24.0, contentMaxWidth = 720.0;

ThemeData buildTheme() {
  final radius = BorderRadius.circular(12);
  OutlineInputBorder border(Color color, [double width = 1]) =>
      OutlineInputBorder(borderRadius: radius, borderSide: BorderSide(color: color, width: width));
  final shape = RoundedRectangleBorder(borderRadius: radius);
  const buttonPadding = EdgeInsets.symmetric(horizontal: 20, vertical: 14);
  return ThemeData(
    useMaterial3: true,
    fontFamily: 'Pretendard',
    scaffoldBackgroundColor: AppColors.page,
    colorScheme: const ColorScheme.light(
      primary: AppColors.brand, onPrimary: Colors.white, secondary: AppColors.accent, surface: AppColors.soft,
      onSurface: AppColors.body, error: AppColors.danger, outline: AppColors.blue200),
    textTheme: const TextTheme(
      headlineLarge: AppText.page, titleLarge: AppText.section, titleMedium: AppText.subtitle,
      bodyLarge: AppText.body, bodyMedium: AppText.label, labelLarge: AppText.button, bodySmall: AppText.control),
    appBarTheme: const AppBarTheme(
      backgroundColor: AppColors.page, surfaceTintColor: Colors.transparent, elevation: 0, scrolledUnderElevation: 0,
      centerTitle: false, titleTextStyle: AppText.section, foregroundColor: AppColors.title),
    filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(
      minimumSize: const Size.fromHeight(52), padding: buttonPadding, shape: shape, textStyle: AppText.button,
      disabledBackgroundColor: AppColors.blue100, disabledForegroundColor: AppColors.muted)),
    textButtonTheme: TextButtonThemeData(style: TextButton.styleFrom(shape: shape, foregroundColor: AppColors.brand, textStyle: AppText.button)),
    inputDecorationTheme: InputDecorationTheme(
      filled: true, fillColor: Colors.white.withValues(alpha: 0.7), hintStyle: AppText.control,
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 18),
      border: border(const Color(0x87A3C4EF)), enabledBorder: border(const Color(0x87A3C4EF)),
      focusedBorder: border(AppColors.accent, 2), errorBorder: border(AppColors.danger), disabledBorder: border(AppColors.blue100)),
    dialogTheme: DialogThemeData(backgroundColor: AppColors.soft, shape: shape, titleTextStyle: AppText.section),
    bottomSheetTheme: const BottomSheetThemeData(backgroundColor: AppColors.soft, surfaceTintColor: Colors.transparent),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: AppColors.soft, indicatorColor: AppColors.blue100, surfaceTintColor: Colors.transparent,
      iconTheme: WidgetStateProperty.resolveWith((s) => IconThemeData(color: s.contains(WidgetState.selected) ? AppColors.brand : AppColors.muted))),
    snackBarTheme: SnackBarThemeData(backgroundColor: AppColors.title, behavior: SnackBarBehavior.floating, shape: shape),
  );
}
