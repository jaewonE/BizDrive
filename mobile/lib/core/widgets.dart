import 'package:material_ui/material_ui.dart';

import 'theme.dart';

/// 흐림 효과를 쓰지 않는 모바일용 패널. 패널 안에 패널을 넣지 않는다.
class Panel extends StatelessWidget {
  const Panel({super.key, required this.child, this.onTap, this.padding = const EdgeInsets.all(20)});
  final Widget child;
  final VoidCallback? onTap;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) => Material(
    color: AppColors.soft,
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18), side: const BorderSide(color: AppColors.blue200)),
    clipBehavior: Clip.antiAlias,
    child: InkWell(onTap: onTap, child: Padding(padding: padding, child: child)));
}

/// 화면 폭을 채우는 보조 버튼. 주요 버튼은 FilledButton이다.
class SecondaryButton extends StatelessWidget {
  const SecondaryButton({super.key, required this.label, required this.onPressed, this.icon});
  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final style = FilledButton.styleFrom(backgroundColor: AppColors.blue100, foregroundColor: AppColors.title);
    return icon == null
        ? FilledButton(style: style, onPressed: onPressed, child: Text(label))
        : FilledButton.icon(style: style, onPressed: onPressed, icon: Icon(icon, size: 20), label: Text(label));
  }
}

enum Tone {
  success(AppColors.successBg, AppColors.successFg), info(AppColors.infoBg, AppColors.infoFg),
  warning(AppColors.warningBg, AppColors.warningFg), danger(AppColors.dangerBg, AppColors.dangerFg),
  neutral(AppColors.soft, AppColors.muted);

  const Tone(this.background, this.foreground);
  final Color background, foreground;
}

class StatusBadge extends StatelessWidget {
  const StatusBadge(this.label, {super.key, this.tone = Tone.neutral});
  final String label;
  final Tone tone;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
    decoration: ShapeDecoration(
      color: tone.background,
      shape: StadiumBorder(side: tone == Tone.neutral ? const BorderSide(color: AppColors.blue200) : BorderSide.none)),
    child: Text(label, style: AppText.control.copyWith(color: tone.foreground, fontWeight: FontWeight.w600)));
}

/// 라벨은 입력칸 위에 둔다.
class Labeled extends StatelessWidget {
  const Labeled({super.key, required this.label, required this.child});
  final String label;
  final Widget child;

  @override
  Widget build(BuildContext context) =>
      Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Text(label, style: AppText.label), const SizedBox(height: 8), child]);
}

class EmptyState extends StatelessWidget {
  const EmptyState(this.message, {super.key});
  final String message;

  @override
  Widget build(BuildContext context) =>
      Padding(padding: const EdgeInsets.symmetric(vertical: 32), child: Center(child: Text(message, style: AppText.body.copyWith(color: AppColors.muted))));
}

class ErrorNote extends StatelessWidget {
  const ErrorNote(this.error, {super.key, this.onRetry});
  final Object error;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    padding: const EdgeInsets.all(16),
    decoration: BoxDecoration(color: AppColors.dangerBg, borderRadius: BorderRadius.circular(12)),
    child: Row(children: [
      Expanded(child: Text('$error', style: AppText.control.copyWith(color: AppColors.dangerFg))),
      if (onRetry != null) TextButton(onPressed: onRetry, child: const Text('다시 시도')),
    ]));
}

/// 화면 공통 여백과 태블릿 최대 폭
class PageBody extends StatelessWidget {
  const PageBody({super.key, required this.children, this.onRefresh, this.bottom});
  final List<Widget> children;
  final Future<void> Function()? onRefresh;
  final Widget? bottom; // 손이 닿는 아래쪽 버튼 영역

  @override
  Widget build(BuildContext context) {
    final list = ListView(
      // 내용이 짧아도 당겨서 새로 고칠 수 있게 한다
      physics: onRefresh == null ? null : const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.all(pagePadding), children: children);
    final content = onRefresh == null ? list : RefreshIndicator(onRefresh: onRefresh!, child: list);
    return SafeArea(child: Center(child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: contentMaxWidth),
      child: Column(children: [
        Expanded(child: content),
        if (bottom != null) Padding(padding: const EdgeInsets.fromLTRB(pagePadding, 8, pagePadding, 16), child: bottom),
      ]))));
  }
}
