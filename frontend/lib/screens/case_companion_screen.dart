import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../l10n/app_copy.dart';
import '../models/demo_case.dart';
import '../theme/app_theme.dart';
import '../widgets/case_companion_widgets.dart';

class CaseCompanionScreen extends StatefulWidget {
  const CaseCompanionScreen({super.key});

  @override
  State<CaseCompanionScreen> createState() => _CaseCompanionScreenState();
}

/// Which full-screen view is shown: the consent notice, the mocked login,
/// or the nine-step demonstration itself.
enum _Gate { notice, login, app }

class _CaseCompanionScreenState extends State<CaseCompanionScreen> {
  _Gate _gate = _Gate.notice;
  bool _isUrdu = false;
  bool _acceptedNotice = false;
  bool _useUsername = false;
  bool _reportGenerated = false;
  int _activeStep = 0;
  final Set<String> _platforms = {};
  final Set<String> _expandedEvidence = {};
  final List<String> _selectedFiles = [];
  String? _chatReply;

  AppCopy get _copy => AppCopy(_isUrdu);
  String t(String key) => _copy(key);

  void _changeLanguage(bool isUrdu) {
    setState(() => _isUrdu = isUrdu);
  }

  void _continueFromNotice() {
    if (_acceptedNotice) {
      setState(() => _gate = _Gate.login);
    }
  }

  void _startDemo() {
    setState(() {
      _gate = _Gate.app;
      _activeStep = 0;
    });
  }

  void _goToStep(int index) {
    setState(() {
      _activeStep = index.clamp(0, DemoCase.stepCount - 1);
      _chatReply = null;
    });
  }

  Future<void> _pickFiles() async {
    try {
      final result = await FilePicker.platform.pickFiles(
        type: FileType.any,
        allowMultiple: true,
      );
      if (!mounted || result == null) return;
      setState(() {
        _selectedFiles.addAll(
          result.files.map((file) => file.name).where(
                (name) => !_selectedFiles.contains(name),
              ),
        );
      });
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('${t('chooseFiles')}: $error'),
          backgroundColor: AppTheme.brick,
        ),
      );
    }
  }

  void _showSosDialog() {
    showDialog<void>(
      context: context,
      builder: (dialogContext) => SosDialog(copy: _copy),
    );
  }

  Widget _languageSwitch({bool onDark = false}) {
    final background = onDark
        ? Colors.white.withValues(alpha: .08)
        : AppTheme.bark.withValues(alpha: .06);
    return Container(
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(999),
      ),
      padding: const EdgeInsets.all(3),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          LanguageChoice(
            label: 'EN',
            selected: !_isUrdu,
            onDark: onDark,
            onTap: () => _changeLanguage(false),
          ),
          LanguageChoice(
            label: 'اردو',
            selected: _isUrdu,
            onDark: onDark,
            onTap: () => _changeLanguage(true),
          ),
        ],
      ),
    );
  }

  Widget _brand({bool onDark = false}) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 34,
          height: 34,
          decoration: const BoxDecoration(
            shape: BoxShape.circle,
            gradient: RadialGradient(
              center: Alignment(-.35, -.4),
              colors: [Color(0xFF9AA873), AppTheme.leather],
            ),
          ),
          child: const Icon(
            Icons.shield_outlined,
            size: 18,
            color: Color(0xFFF6EFDD),
          ),
        ),
        const SizedBox(width: 10),
        Text(
          'FardNama',
          style: TextStyle(
            fontFamily: 'Georgia',
            fontSize: 20,
            fontWeight: FontWeight.w600,
            color: onDark ? const Color(0xFFF5F2DE) : AppTheme.bark,
          ),
        ),
      ],
    );
  }

  Widget _gateScreen({required Widget child}) {
    return Container(
      decoration: const BoxDecoration(
        gradient: RadialGradient(
          center: Alignment(-.85, -.95),
          radius: 1.4,
          colors: [Color(0xFFE2E7D3), AppTheme.beige],
        ),
      ),
      child: SafeArea(
        child: Stack(
          children: [
            PositionedDirectional(
              top: 18,
              end: 22,
              child: _languageSwitch(),
            ),
            Center(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(18, 70, 18, 24),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 520),
                  child: child,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _gateCard({required List<Widget> children}) {
    return Container(
      padding: EdgeInsets.all(
        MediaQuery.of(context).size.width < 560 ? 22 : 36,
      ),
      decoration: BoxDecoration(
        color: AppTheme.paper,
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: AppTheme.line),
        boxShadow: [
          BoxShadow(
            color: AppTheme.bark.withValues(alpha: .14),
            blurRadius: 42,
            offset: const Offset(0, 18),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: children,
      ),
    );
  }

  Widget _noticeScreen() {
    final items = [
      ('§', 'pecaAligned', 'pecaBody'),
      ('🔒', 'privateTitle', 'privateBody'),
      ('✋', 'noAutoTitle', 'noAutoBody'),
      ('🕊', 'deleteTitle', 'deleteBody'),
      ('🪪', 'caseIdTitle', 'caseIdBody'),
      ('☎', 'emergencyTitle', 'emergencyBody'),
    ];
    return _gateScreen(
      child: _gateCard(
        children: [
          _brand(),
          const SizedBox(height: 22),
          Text(t('beforeContinue'), style: _gateTitleStyle()),
          const SizedBox(height: 6),
          Text(t('readRights'), style: _gateSubtitleStyle()),
          const SizedBox(height: 14),
          ConstrainedBox(
            constraints: const BoxConstraints(maxHeight: 330),
            child: ListView.separated(
              shrinkWrap: true,
              itemCount: items.length,
              separatorBuilder: (_, __) => const SizedBox(height: 14),
              itemBuilder: (context, index) {
                final item = items[index];
                return NoticeItem(
                  iconText: item.$1,
                  title: t(item.$2),
                  body: t(item.$3),
                );
              },
            ),
          ),
          const SizedBox(height: 14),
          Material(
            color: Colors.transparent,
            child: CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              activeColor: AppTheme.olive,
              value: _acceptedNotice,
              onChanged: (value) =>
                  setState(() => _acceptedNotice = value ?? false),
              title: Text(
                t('agreeNotice'),
                style: const TextStyle(
                  color: AppTheme.inkSoft,
                  fontSize: 12.5,
                ),
              ),
            ),
          ),
          const SizedBox(height: 4),
          SizedBox(
            width: double.infinity,
            child: FilledButton(
              onPressed: _acceptedNotice ? _continueFromNotice : null,
              child: Text(t('continue')),
            ),
          ),
          const SizedBox(height: 14),
          _demoNotice(),
        ],
      ),
    );
  }

  Widget _loginScreen() {
    return _gateScreen(
      child: _gateCard(
        children: [
          _brand(),
          const SizedBox(height: 22),
          Text(t('welcomeBack'), style: _gateTitleStyle()),
          const SizedBox(height: 6),
          Text(t('loginSub'), style: _gateSubtitleStyle()),
          const SizedBox(height: 18),
          Container(
            padding: const EdgeInsets.all(4),
            decoration: BoxDecoration(
              color: AppTheme.paper2,
              borderRadius: BorderRadius.circular(11),
            ),
            child: Row(
              children: [
                LoginTab(
                  label: t('caseNumber'),
                  selected: !_useUsername,
                  onTap: () => setState(() => _useUsername = false),
                ),
                LoginTab(
                  label: t('username'),
                  selected: _useUsername,
                  onTap: () => setState(() => _useUsername = true),
                ),
              ],
            ),
          ),
          const SizedBox(height: 20),
          if (!_useUsername) ...[
            _fieldLabel(t('caseNumber'), t('assignedHint')),
            const SizedBox(height: 6),
            _loginField(initialValue: DemoCase.caseNumber),
          ] else ...[
            _fieldLabel(t('username')),
            const SizedBox(height: 6),
            _loginField(hint: t('usernameHint')),
          ],
          const SizedBox(height: 14),
          _fieldLabel(t('password'), _useUsername ? null : t('passwordHint')),
          const SizedBox(height: 6),
          _loginField(hint: '••••••••', obscure: true),
          const SizedBox(height: 18),
          SizedBox(
            width: double.infinity,
            child: FilledButton(
              onPressed: _startDemo,
              child: Text(t('login')),
            ),
          ),
          const SizedBox(height: 14),
          Text(t('loginNote'), style: _smallNoteStyle()),
          const SizedBox(height: 12),
          _demoNotice(),
        ],
      ),
    );
  }

  Widget _loginField({
    String? initialValue,
    String? hint,
    bool obscure = false,
  }) {
    return TextFormField(
      initialValue: initialValue,
      obscureText: obscure,
      textDirection: initialValue != null ? TextDirection.ltr : null,
      decoration: InputDecoration(
        hintText: hint,
        filled: true,
        fillColor: AppTheme.paper2,
        contentPadding:
            const EdgeInsets.symmetric(horizontal: 13, vertical: 11),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: AppTheme.line),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: AppTheme.olive),
        ),
      ),
    );
  }

  Widget _fieldLabel(String label, [String? hint]) {
    return RichText(
      text: TextSpan(
        style: const TextStyle(
          color: AppTheme.bark,
          fontSize: 12,
          fontWeight: FontWeight.w600,
        ),
        children: [
          TextSpan(text: label),
          if (hint != null)
            TextSpan(
              text: '  $hint',
              style: const TextStyle(
                color: AppTheme.inkSoft,
                fontWeight: FontWeight.normal,
              ),
            ),
        ],
      ),
    );
  }

  TextStyle _gateTitleStyle() => const TextStyle(
        color: AppTheme.bark,
        fontFamily: 'Georgia',
        fontSize: 23,
        fontWeight: FontWeight.w600,
      );

  TextStyle _gateSubtitleStyle() => const TextStyle(
        color: AppTheme.inkSoft,
        fontSize: 13.5,
        height: 1.65,
      );

  TextStyle _smallNoteStyle() => const TextStyle(
        color: AppTheme.inkSoft,
        fontSize: 11.5,
        height: 1.55,
      );

  Widget _demoNotice() {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
      decoration: BoxDecoration(
        color: AppTheme.sage2,
        border: Border.all(color: const Color(0xFFD9E2C6)),
        borderRadius: BorderRadius.circular(9),
      ),
      child: Text(
        '${t('demoMode')} · ${t('demoDisclaimer')}',
        style: const TextStyle(
          color: AppTheme.oliveDeep,
          fontSize: 11,
          height: 1.45,
        ),
      ),
    );
  }

  Widget _sidebar() {
    return Container(
      width: 280,
      height: double.infinity,
      padding: const EdgeInsets.fromLTRB(22, 24, 22, 20),
      decoration: const BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [Color(0xFF3A4028), Color(0xFF262B19)],
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Flexible(
                child: FittedBox(
                  alignment: AlignmentDirectional.centerStart,
                  fit: BoxFit.scaleDown,
                  child: _brand(onDark: true),
                ),
              ),
              _languageSwitch(onDark: true),
            ],
          ),
          Padding(
            padding: const EdgeInsetsDirectional.fromSTEB(44, 9, 0, 20),
            child: Text(
              t('brandTagline'),
              style: const TextStyle(
                color: Color(0xFFAEB48F),
                fontSize: 12.5,
                height: 1.5,
              ),
            ),
          ),
          Expanded(
            child: ListView.builder(
              itemCount: DemoCase.stepCount,
              itemBuilder: (context, index) => _sidebarStep(index),
            ),
          ),
          const Divider(color: Color(0x22FFFFFF)),
          Text(
            '${t('signedIn')}  ${DemoCase.caseNumber}\n${t('privacyNote')}',
            style: const TextStyle(
              color: Color(0xFF8D9271),
              fontSize: 11.5,
              height: 1.7,
            ),
          ),
        ],
      ),
    );
  }

  Widget _sidebarStep(int index) {
    final active = index == _activeStep;
    final done = index < _activeStep;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: InkWell(
        borderRadius: BorderRadius.circular(8),
        onTap: () => _goToStep(index),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 9),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 31,
                height: 31,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: active
                      ? AppTheme.chestnut
                      : done
                          ? AppTheme.oliveDeep
                          : const Color(0xFF2F3521),
                  border: Border.all(
                    color: active
                        ? const Color(0xFFC3CB9F)
                        : done
                            ? const Color(0xFF7C8657)
                            : const Color(0xFF5C6540),
                  ),
                ),
                child: Center(
                  child: Text(
                    done ? '✓' : '${index + 1}',
                    style: TextStyle(
                      color: active ? AppTheme.bark : const Color(0xFFE5E7CE),
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 13),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        t('stepTitle$index'),
                        style: TextStyle(
                          color: active
                              ? const Color(0xFFFAF8E8)
                              : const Color(0xFFE7E5CC),
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        t('stepDesc$index'),
                        style: const TextStyle(
                          color: Color(0xFF8D9271),
                          fontSize: 11,
                          height: 1.4,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _mobileNavigation() {
    return Container(
      color: const Color(0xFF303621),
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 10),
      child: Column(
        children: [
          Row(
            children: [
              Expanded(child: _brand(onDark: true)),
              _languageSwitch(onDark: true),
            ],
          ),
          const SizedBox(height: 9),
          SizedBox(
            height: 59,
            child: ListView.builder(
              scrollDirection: Axis.horizontal,
              itemCount: DemoCase.stepCount,
              itemBuilder: (context, index) {
                final active = index == _activeStep;
                final done = index < _activeStep;
                return InkWell(
                  onTap: () => _goToStep(index),
                  child: SizedBox(
                    width: 73,
                    child: Column(
                      children: [
                        Container(
                          width: 27,
                          height: 27,
                          decoration: BoxDecoration(
                            shape: BoxShape.circle,
                            color: active
                                ? AppTheme.chestnut
                                : done
                                    ? AppTheme.oliveDeep
                                    : const Color(0xFF2F3521),
                            border: Border.all(
                              color: active
                                  ? const Color(0xFFC3CB9F)
                                  : const Color(0xFF5C6540),
                            ),
                          ),
                          child: Center(
                            child: Text(
                              done ? '✓' : '${index + 1}',
                              style: const TextStyle(
                                color: Color(0xFFF5F2DE),
                                fontSize: 11,
                              ),
                            ),
                          ),
                        ),
                        const SizedBox(height: 3),
                        Text(
                          t('stepTitle$index'),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            color: active
                                ? const Color(0xFFFAF8E8)
                                : const Color(0xFFE7E5CC),
                            fontSize: 9.5,
                          ),
                        ),
                      ],
                    ),
                  ),
                );
              },
            ),
          ),
        ],
      ),
    );
  }

  Widget _appScreen() {
    return LayoutBuilder(
      builder: (context, constraints) {
        final compact = constraints.maxWidth < 780;
        final content = Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (compact) _mobileNavigation(),
            Expanded(
              child: Stack(
                children: [
                  SingleChildScrollView(
                    key: ValueKey('step-$_activeStep-$_isUrdu'),
                    padding: EdgeInsetsDirectional.fromSTEB(
                      compact ? 16 : 52,
                      compact ? 24 : 40,
                      compact ? 16 : 52,
                      92,
                    ),
                    child: Align(
                      alignment: AlignmentDirectional.topStart,
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 980),
                        child: _mainContent(),
                      ),
                    ),
                  ),
                  PositionedDirectional(
                    end: compact ? 14 : 26,
                    bottom: compact ? 14 : 26,
                    child: _sosButton(compact),
                  ),
                ],
              ),
            ),
          ],
        );

        return Row(
          children: [
            if (!compact) _sidebar(),
            Expanded(child: content),
          ],
        );
      },
    );
  }

  Widget _mainContent() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          t('stepOf').replaceAll('{n}', '${_activeStep + 1}'),
          style: const TextStyle(
            color: AppTheme.inkSoft,
            fontSize: 12.5,
            fontWeight: FontWeight.w600,
            letterSpacing: .3,
          ),
        ),
        const SizedBox(height: 11),
        Container(
          width: 38,
          height: 4,
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(4),
            gradient: const LinearGradient(
              colors: [AppTheme.olive, AppTheme.chestnut],
            ),
          ),
        ),
        const SizedBox(height: 14),
        _buildStep(),
        const SizedBox(height: 30),
        const Divider(color: AppTheme.line),
        const SizedBox(height: 18),
        _stepNavigation(),
      ],
    );
  }

  Widget _pageHeading(String title, String description) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 24),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: _gateTitleStyle().copyWith(fontSize: 30)),
          const SizedBox(height: 7),
          Text(
            description,
            style: const TextStyle(
              color: AppTheme.inkSoft,
              fontSize: 14.5,
              height: 1.7,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildStep() {
    switch (_activeStep) {
      case 0:
        return _uploadStep();
      case 1:
        return _processingStep();
      case 2:
        return _classificationStep();
      case 3:
        return _assessmentStep();
      case 4:
        return _timelineStep();
      case 5:
        return _vaultStep();
      case 6:
        return _reportStep();
      case 7:
        return _supportStep();
      default:
        return _safetyStep();
    }
  }

  Widget _uploadStep() {
    const platformOptions = [
      'whatsapp',
      'instagram',
      'messenger',
      'discord',
      'snapchat',
      'plainText',
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _pageHeading(t('uploadTitle'), t('uploadDesc')),
        DemoCard(
          child: Column(
            children: [
              Container(
                width: double.infinity,
                padding: const EdgeInsets.fromLTRB(18, 36, 18, 30),
                decoration: BoxDecoration(
                  color: AppTheme.sage2,
                  border: Border.all(
                    color: AppTheme.oliveSoft,
                    style: BorderStyle.solid,
                  ),
                  borderRadius: BorderRadius.circular(14),
                ),
                child: Column(
                  children: [
                    const Icon(
                      Icons.cloud_upload_outlined,
                      size: 44,
                      color: AppTheme.olive,
                    ),
                    const SizedBox(height: 13),
                    Text(
                      t('dropTitle'),
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                        color: AppTheme.bark,
                        fontSize: 14.5,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      t('dropDesc'),
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                        color: AppTheme.inkSoft,
                        fontSize: 12.5,
                        height: 1.5,
                      ),
                    ),
                    const SizedBox(height: 15),
                    Wrap(
                      spacing: 7,
                      runSpacing: 7,
                      alignment: WrapAlignment.center,
                      children: [
                        for (final platform in platformOptions)
                          FilterChip(
                            label: Text(t(platform)),
                            selected: _platforms.contains(platform),
                            onSelected: (selected) {
                              setState(() {
                                if (selected) {
                                  _platforms.add(platform);
                                } else {
                                  _platforms.remove(platform);
                                }
                              });
                            },
                            showCheckmark: false,
                            backgroundColor: AppTheme.sage,
                            selectedColor: AppTheme.olive,
                            labelStyle: TextStyle(
                              color: _platforms.contains(platform)
                                  ? Colors.white
                                  : AppTheme.oliveDeep,
                              fontSize: 11.5,
                            ),
                            side: const BorderSide(color: Color(0xFFCFDBB8)),
                          ),
                      ],
                    ),
                    const SizedBox(height: 14),
                    OutlinedButton.icon(
                      onPressed: _pickFiles,
                      icon: const Icon(Icons.attach_file),
                      label: Text(t('chooseFiles')),
                    ),
                    if (_selectedFiles.isNotEmpty) ...[
                      const SizedBox(height: 12),
                      Text(
                        t('filesSelected').replaceAll(
                          '{count}',
                          '${_selectedFiles.length}',
                        ),
                        style: const TextStyle(
                          color: AppTheme.oliveDeep,
                          fontSize: 12.5,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      for (final file in _selectedFiles)
                        Padding(
                          padding: const EdgeInsets.only(top: 4),
                          child: Text(
                            file,
                            textAlign: TextAlign.center,
                            style: const TextStyle(
                              color: AppTheme.inkSoft,
                              fontSize: 12,
                            ),
                          ),
                        ),
                    ],
                  ],
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 18),
        _twoColumn(
          DemoCard(
            title: t('captureTitle'),
            subtitle: t('captureSub'),
            child: _fieldList([
              ('timestamp', 'autoDetected'),
              ('deviceSource', 'autoDetected'),
              ('platform', 'autoDetected'),
              ('fileSize', 'autoDetected'),
            ]),
          ),
          DemoCard(
            title: t('accountTitle'),
            subtitle: t('accountSub'),
            child: _fieldList([
              ('signIn', 'secureLogin'),
              ('caseCreated', 'Sep 2, 2026'),
              ('passwordReset', 'anytime'),
              ('access', 'onlyYou'),
            ]),
          ),
        ),
        const SizedBox(height: 18),
        Disclaimer(text: t('controlNote')),
      ],
    );
  }

  Widget _processingStep() {
    final tasks = [
      (true, 'textExtracted', 'IMG_0231.png · WhatsApp'),
      (true, 'chatParsed', 'export.json · Instagram'),
      (true, 'fingerprintRecorded', 'fingerprintSub'),
      (false, 'readingDocument', 'complaint_notes.docx'),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _pageHeading(t('processingTitle'), t('processingDesc')),
        DemoCard(
          title: t('queueTitle'),
          subtitle: t('queueSub'),
          child: Column(
            children: [
              for (final task in tasks)
                ProcessingRow(
                  isDone: task.$1,
                  title: t(task.$2),
                  detail: task.$3 == 'fingerprintSub' ? t(task.$3) : task.$3,
                  status: t(task.$1 ? 'done' : 'inProgress'),
                ),
            ],
          ),
        ),
        const SizedBox(height: 18),
        DemoCard(
          title: t('quietCheck'),
          subtitle: t('quietSub'),
          child: Recommendation(text: t('quietBody')),
        ),
        const SizedBox(height: 18),
        _elaReportCard(),
      ],
    );
  }

  Widget _elaReportCard() {
    return DemoCard(
      title: t('elaTitle'),
      subtitle: t('elaSub'),
      child: Column(
        children: [
          for (final finding in DemoCase.elaFindings)
            ElaFindingRow(finding: finding, copy: _copy),
          const SizedBox(height: 8),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: Text(
              t('editRegionCheck'),
              style: const TextStyle(
                color: AppTheme.bark,
                fontSize: 13,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
          for (final check in DemoCase.elaEditChecks)
            ElaEditCheckRow(check: check, copy: _copy),
          const SizedBox(height: 10),
          Recommendation(text: t('elaCaution')),
        ],
      ),
    );
  }

  Widget _classificationStep() {
    final rows = [
      ('threats', 88),
      ('harassment', 74),
      ('doxxing', 52),
      ('impersonation', 23),
      ('hateSpeech', 12),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _pageHeading(t('classificationTitle'), t('classificationDesc')),
        DemoCard(
          title: t('patternsTitle'),
          subtitle: t('basedOnItems'),
          child: Column(
            children: [
              for (final row in rows)
                PatternBar(label: t(row.$1), value: row.$2),
            ],
          ),
        ),
        const SizedBox(height: 18),
        DemoCard(
          title: t('closerLook'),
          subtitle: t('clusterExample'),
          child: Recommendation(text: t('clusterText')),
        ),
      ],
    );
  }

  Widget _assessmentStep() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _pageHeading(t('assessmentTitle'), t('assessmentDesc')),
        DemoCard(
          title: t('overallSeverity'),
          subtitle: t('severitySub'),
          child: LayoutBuilder(
            builder: (context, constraints) {
              final badge = Container(
                width: 118,
                height: 118,
                decoration: const BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: RadialGradient(
                    center: Alignment(-.35, -.4),
                    colors: [Color(0xFF9A4A38), Color(0xFF6E2E22)],
                  ),
                ),
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Text(
                      t('critical'),
                      textAlign: TextAlign.center,
                      style: const TextStyle(
                        color: Color(0xFFF6EADD),
                        fontFamily: 'Georgia',
                        fontSize: 19,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    Text(
                      t('priorityReview'),
                      style: const TextStyle(
                        color: Color(0xFFE8D5C8),
                        fontSize: 10,
                      ),
                    ),
                  ],
                ),
              );
              final scale = Column(
                children: [
                  SeverityRow(t('low'), const Color(0xFFAEB48C)),
                  SeverityRow(t('medium'), AppTheme.chestnut),
                  SeverityRow(t('high'), const Color(0xFFA85B3F)),
                  SeverityRow(t('critical'), AppTheme.brick),
                ],
              );
              if (constraints.maxWidth < 520) {
                return Column(
                  children: [badge, const SizedBox(height: 18), scale],
                );
              }
              return Row(
                children: [
                  badge,
                  const SizedBox(width: 28),
                  Expanded(child: scale),
                ],
              );
            },
          ),
        ),
        const SizedBox(height: 18),
        _twoColumn(
          DemoCard(
            title: t('legalGrounding'),
            subtitle: t('mappedReference'),
            child: _keyValueList([
              (t('category'), 'PECA 2016'),
              (t('relevantSection'), t('legalSectionValue')),
              (t('reportingBody'), t('fia')),
            ]),
          ),
          DemoCard(
            title: t('checksTitle'),
            subtitle: t('checksSub'),
            child: _fieldList([
              ('evidenceMatches', 'yes'),
              ('filesOriginal', 'yesUnedited'),
              ('escalating', 'yes'),
              ('repeatedMessages', 'noneFound'),
            ]),
          ),
        ),
        const SizedBox(height: 18),
        DemoCard(
          title: t('recommendation'),
          child: Recommendation(text: t('recommendationBody')),
        ),
      ],
    );
  }

  Widget _timelineStep() {
    final events = [
      ('Aug 28, 2026 · 9:14 PM', 'firstContact', 'firstContactDesc', false),
      (
        'Aug 30, 2026 · 11:02 PM',
        'messagesRepeat',
        'messagesRepeatDesc',
        false
      ),
      ('Sep 1, 2026 · 8:47 PM', 'directThreat', 'directThreatDesc', true),
      ('Sep 2, 2026 · 7:20 PM', 'detailsShared', 'detailsSharedDesc', true),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _pageHeading(t('timelineTitle'), t('timelineDesc')),
        DemoCard(
          child: Column(
            children: [
              for (int i = 0; i < events.length; i++)
                TimelineEvent(
                  date: events[i].$1,
                  title: t(events[i].$2),
                  detail: t(events[i].$3),
                  isCritical: events[i].$4,
                  isLast: i == events.length - 1,
                ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _vaultStep() {
    final entries = [
      ('IMG_0231.png', 'addedWhatsApp', Icons.image_outlined, 'WhatsApp'),
      (
        'instagram_export.json',
        'addedInstagram',
        Icons.forum_outlined,
        'Instagram'
      ),
      ('personal_notes.txt', 'addedNotes', Icons.description_outlined, 'Notes'),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _pageHeading(t('vaultTitle'), t('vaultDesc')),
        DemoCard(
          child: Column(
            children: [
              for (final entry in entries)
                VaultEntry(
                  filename: entry.$1,
                  subtitle: t(entry.$2),
                  icon: entry.$3,
                  label: entry.$4,
                  expanded: _expandedEvidence.contains(entry.$1),
                  onTap: () {
                    setState(() {
                      if (_expandedEvidence.contains(entry.$1)) {
                        _expandedEvidence.remove(entry.$1);
                      } else {
                        _expandedEvidence.add(entry.$1);
                      }
                    });
                  },
                  copy: _copy,
                ),
            ],
          ),
        ),
        const SizedBox(height: 10),
        Text(
          t('vaultDisclosure'),
          style: const TextStyle(
            color: AppTheme.inkSoft,
            fontSize: 11.5,
            height: 1.5,
          ),
        ),
      ],
    );
  }

  Widget _reportStep() {
    final reportSections = [
      ('summary', 'summaryValue'),
      ('severity', 'severityValue'),
      ('legalReference', 'legalValue'),
      ('evidence', 'evidenceValue'),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _pageHeading(t('reportTitle'), t('reportDesc')),
        _twoColumn(
          DemoCard(
            title: t('includedTitle'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (final item in [
                  'caseSummary',
                  'timeline',
                  'severityNotes',
                  'fingerprints',
                  'nextSteps',
                ])
                  FieldRow(label: t(item), value: t('included')),
                const SizedBox(height: 14),
                FilledButton.icon(
                  onPressed: () => setState(() => _reportGenerated = true),
                  icon: const Icon(Icons.description_outlined),
                  label: Text(
                    _reportGenerated
                        ? t('reportGenerated')
                        : t('generateReport'),
                  ),
                ),
              ],
            ),
          ),
          DemoCard(
            child: Container(
              width: double.infinity,
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                color: AppTheme.paper,
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: AppTheme.line),
              ),
              child: _reportGenerated
                  ? Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          t('reportHeading'),
                          style: const TextStyle(
                            fontFamily: 'Georgia',
                            color: AppTheme.bark,
                            fontSize: 16,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        const SizedBox(height: 4),
                        Text(t('reportPrepared'), style: _smallNoteStyle()),
                        const SizedBox(height: 16),
                        for (final section in reportSections)
                          Padding(
                            padding: const EdgeInsets.only(bottom: 12),
                            child: ReportSection(
                              title: t(section.$1),
                              body: t(section.$2),
                            ),
                          ),
                      ],
                    )
                  : Center(
                      child: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 26),
                        child: Column(
                          children: [
                            const Icon(
                              Icons.description_outlined,
                              color: AppTheme.oliveSoft,
                              size: 30,
                            ),
                            const SizedBox(height: 12),
                            Text(
                              t('reportNotGenerated'),
                              textAlign: TextAlign.center,
                              style: _smallNoteStyle(),
                            ),
                          ],
                        ),
                      ),
                    ),
            ),
          ),
        ),
        const SizedBox(height: 18),
        Disclaimer(text: t('reportDisclaimer')),
      ],
    );
  }

  Widget _supportStep() {
    final replies = [
      ('showAddress', 'addressReply'),
      ('whatToBring', 'bringReply'),
      ('notReady', 'notReadyReply'),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _pageHeading(t('supportTitle'), t('supportDesc')),
        DemoCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              ChatBubble(text: t('botIntro')),
              ChatBubble(text: t('userQuestion'), isUser: true),
              ChatBubble(
                text:
                    '${t('botAnswer')}\n\n${t('officeName')}\n${t('officeSub')}',
              ),
              if (_chatReply case final reply?)
                ChatBubble(text: reply, isUser: true),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final option in replies)
                    ActionChip(
                      label: Text(t(option.$1)),
                      onPressed: () =>
                          setState(() => _chatReply = t(option.$2)),
                      backgroundColor: AppTheme.sage,
                      side: const BorderSide(color: Color(0xFFCFDBB8)),
                    ),
                ],
              ),
            ],
          ),
        ),
        const SizedBox(height: 18),
        _twoColumn(
          DemoCard(
            title: t('beforeGoing'),
            child: _fieldList([
              ('reportReady', 'ready'),
              ('validId', 'bringAlong'),
              ('evidenceCopy', 'optional'),
            ]),
          ),
          DemoCard(
            title: t('needNow'),
            child: _fieldList([
              ('trustedContact', 'notify'),
              ('helpline', 'available24h'),
            ]),
          ),
        ),
      ],
    );
  }

  Widget _safetyStep() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _pageHeading(t('safetyTitle'), t('safetyDesc')),
        DemoCard(
          title: t('sosFeature'),
          subtitle: t('alwaysVisible'),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Recommendation(text: t('sosBody')),
              const SizedBox(height: 15),
              FilledButton(
                onPressed: _showSosDialog,
                child: Text(t('tryNow')),
              ),
            ],
          ),
        ),
        const SizedBox(height: 18),
        _twoColumn(
          DemoCard(
            title: t('whoNotified'),
            child: Column(
              children: [
                FieldRow(label: t('contactOne'), value: t('motherAmina')),
                FieldRow(label: t('contactTwo'), value: t('friendZara')),
                FieldRow(label: t('messageSent'), value: t('locationWarning')),
                const SizedBox(height: 10),
                Text(t('manageContacts'), style: _smallNoteStyle()),
              ],
            ),
          ),
          DemoCard(
            title: t('feelUnsafe'),
            child: Column(
              children: [
                FieldRow(
                    label: t('nearestPolice'), value: t('shownAutomatically')),
                FieldRow(
                    label: t('nearestFia'), value: t('shownAutomatically')),
                FieldRow(label: t('busySpace'), value: t('shownAutomatically')),
                const SizedBox(height: 10),
                Text(t('moveSafe'), style: _smallNoteStyle()),
              ],
            ),
          ),
        ),
        const SizedBox(height: 18),
        Disclaimer(text: t('emergencyDisclaimer')),
      ],
    );
  }

  Widget _twoColumn(Widget first, Widget second) {
    return LayoutBuilder(
      builder: (context, constraints) {
        if (constraints.maxWidth < 650) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              first,
              const SizedBox(height: 14),
              second,
            ],
          );
        }
        return Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(child: first),
            const SizedBox(width: 20),
            Expanded(child: second),
          ],
        );
      },
    );
  }

  Widget _fieldList(List<(String, String)> items) {
    return Column(
      children: [
        for (int index = 0; index < items.length; index++)
          FieldRow(
            label: t(items[index].$1),
            value: t(items[index].$2),
            last: index == items.length - 1,
          ),
      ],
    );
  }

  Widget _keyValueList(List<(String, String)> items) {
    return Column(
      children: [
        for (final item in items) FieldRow(label: item.$1, value: item.$2),
      ],
    );
  }

  Widget _stepNavigation() {
    final first = _activeStep == 0;
    final last = _activeStep == DemoCase.stepCount - 1;
    return LayoutBuilder(
      builder: (context, constraints) {
        final compact = constraints.maxWidth < 500;
        final back = first
            ? Text(t('start'), style: _smallNoteStyle())
            : OutlinedButton.icon(
                onPressed: () => _goToStep(_activeStep - 1),
                icon: const Icon(Icons.chevron_left, size: 18),
                label: Text(t('back')),
              );
        final next = last
            ? Text(t('allSteps'), style: _smallNoteStyle())
            : FilledButton.icon(
                onPressed: () => _goToStep(_activeStep + 1),
                icon: const Icon(Icons.chevron_right, size: 18),
                label: Text(
                  '${t('continueTo')} "${t('stepTitle${_activeStep + 1}')}"',
                ),
              );
        if (compact) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              next,
              const SizedBox(height: 10),
              back,
            ],
          );
        }
        return Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [back, next],
        );
      },
    );
  }

  Widget _sosButton(bool compact) {
    return Tooltip(
      message: t('sosFeature'),
      child: GestureDetector(
        onDoubleTap: _showSosDialog,
        child: Container(
          width: compact ? 54 : 60,
          height: compact ? 54 : 60,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: AppTheme.brick,
            border: Border.all(
                color: AppTheme.brick.withValues(alpha: .42), width: 5),
            boxShadow: [
              BoxShadow(
                color: AppTheme.brick.withValues(alpha: .28),
                blurRadius: 18,
                offset: const Offset(0, 6),
              ),
            ],
          ),
          child: const Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(Icons.shield_outlined, color: Color(0xFFF8F1E1), size: 20),
              Text(
                'SOS',
                style: TextStyle(
                  color: Color(0xFFF8F1E1),
                  fontSize: 10.5,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Directionality(
      textDirection: _isUrdu ? TextDirection.rtl : TextDirection.ltr,
      child: Scaffold(
        body: SafeArea(
          child: switch (_gate) {
            _Gate.notice => _noticeScreen(),
            _Gate.login => _loginScreen(),
            _Gate.app => _appScreen(),
          },
        ),
      ),
    );
  }
}
