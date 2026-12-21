import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../core/models.dart';
import '../../core/theme.dart';
import '../../core/widgets.dart';

String cardLabel(String? type) => switch (type) {
  'CORPORATE' => '법인카드',
  'PERSONAL' => '개인카드',
  _ => '-',
};

/// 영수증에서 읽은 주유 내용. AI 값은 제안이고 사용자가 확인해 저장해야 기록이 된다.
class RefuelTile extends StatefulWidget {
  const RefuelTile({super.key, required this.refuel, required this.waitingUpload, required this.readOnly, required this.onSave});
  final Refuel refuel;
  final bool waitingUpload, readOnly;
  /// 실패하면 서버가 준 메시지를 돌려준다.
  final Future<String?> Function(double liters, int amount, String cardType) onSave;

  @override
  State<RefuelTile> createState() => _RefuelTileState();
}

class _RefuelTileState extends State<RefuelTile> {
  late final TextEditingController _liters;
  late final TextEditingController _amount;
  late String? _card;
  bool _editing = false, _saving = false;
  String? _error;

  Refuel get _r => widget.refuel;
  bool get _saved => _r.liters != null && _r.amount != null && _r.cardType != null;
  bool get _suggested => !_saved && (_r.aiLiters != null || _r.aiAmount != null || _r.suggestedCardType != null);
  bool get _reading => !_saved && !_suggested && (_r.status == 'AWAITING_UPLOAD' || _r.status == 'QUEUED' || _r.status == 'ANALYZING');

  @override
  void initState() {
    super.initState();
    _liters = TextEditingController();
    _amount = TextEditingController();
    _fill();
  }

  void _fill() {
    final liters = _r.liters ?? _r.aiLiters;
    final amount = _r.amount ?? _r.aiAmount;
    _liters.text = liters == null ? '' : '$liters';
    _amount.text = amount == null ? '' : '$amount';
    _card = _r.cardType ?? _r.suggestedCardType;
  }

  @override
  void dispose() {
    _liters.dispose();
    _amount.dispose();
    super.dispose();
  }

  double? get _litersValue => double.tryParse(_liters.text);
  int? get _amountValue => int.tryParse(_amount.text);
  bool get _complete => (_litersValue ?? 0) > 0 && _amountValue != null && _card != null;

  Future<void> _save() async {
    setState(() {
      _saving = true;
      _error = null;
    });
    final error = await widget.onSave(_litersValue!, _amountValue!, _card!);
    if (!mounted) return;
    setState(() {
      _saving = false;
      _error = error;
      if (error == null) _editing = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    final children = <Widget>[];
    if (widget.waitingUpload) {
      children.addAll([const StatusBadge('영수증 전송 대기', tone: Tone.warning), const SizedBox(height: 8), const Text('연결되면 영수증을 읽습니다', style: AppText.control)]);
    } else if (_reading) {
      children.add(const Row(children: [
        SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2)),
        SizedBox(width: 12),
        Flexible(child: Text('영수증을 읽는 중', style: AppText.body)),
      ]));
    } else if (_saved && !_editing) {
      children.addAll([
        Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          const StatusBadge('확인됨', tone: Tone.success),
          Text('${_r.liters} L', style: AppText.label),
          Text(formatWon(_r.amount), style: AppText.label),
          Text(cardLabel(_r.cardType), style: AppText.label),
        ]),
        if (!widget.readOnly) TextButton(onPressed: () => setState(() => _editing = true), child: const Text('수정')),
      ]);
    } else {
      children.addAll([
        StatusBadge(_suggested ? '확인 필요' : '직접 입력', tone: Tone.warning),
        if (_suggested) const Padding(padding: EdgeInsets.only(top: 8), child: Text('읽은 값입니다. 맞는지 확인하고 저장하세요', style: AppText.control)),
        if (_r.aiCardLast4 != null) Padding(padding: const EdgeInsets.only(top: 4), child: Text('카드 끝 ${_r.aiCardLast4}', style: AppText.control)),
        const SizedBox(height: 16),
        Labeled(label: '주유량 (L)', child: TextField(
          controller: _liters, enabled: !widget.readOnly, onChanged: (_) => setState(() {}),
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          inputFormatters: [FilteringTextInputFormatter.allow(RegExp(r'[0-9.]'))])),
        const SizedBox(height: 16),
        Labeled(label: '금액 (원)', child: TextField(
          controller: _amount, enabled: !widget.readOnly, onChanged: (_) => setState(() {}), keyboardType: TextInputType.number,
          inputFormatters: [FilteringTextInputFormatter.digitsOnly])),
        const SizedBox(height: 16),
        Labeled(label: '카드', child: SegmentedButton<String>(
          showSelectedIcon: false, emptySelectionAllowed: true,
          segments: const [ButtonSegment(value: 'CORPORATE', label: Text('법인카드')), ButtonSegment(value: 'PERSONAL', label: Text('개인카드'))],
          selected: {?_card},
          onSelectionChanged: widget.readOnly ? null : (s) => setState(() => _card = s.firstOrNull))),
        if (_error != null) ...[const SizedBox(height: 12), ErrorNote(_error!)],
        const SizedBox(height: 16),
        FilledButton(onPressed: widget.readOnly || !_complete || _saving ? null : _save, child: Text(_saving ? '저장 중' : '확인하고 저장')),
      ]);
    }
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(color: Colors.white.withValues(alpha: 0.6), borderRadius: BorderRadius.circular(12), border: Border.all(color: AppColors.blue200)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children));
  }
}
