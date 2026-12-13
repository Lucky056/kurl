import 'package:flutter/material.dart';
import 'package:kurl/app/routes/settings/auth_form.dart';
import 'package:kurl/app/routes/settings/profile_view.dart';
import 'package:kurl/app/routes/settings/reset_password_form.dart';
import 'package:kurl/app/routes/settings/settings_style.dart';
import 'package:kurl/models/streaming_provider.dart';
import 'package:kurl/models/user.dart';
import 'package:kurl/services/auth_service.dart';
import 'package:kurl/utils/url_state.dart';

// Lazy, so it runs once per page load. A deep link can mount this screen more
// than once, and the provider's code only works once.
final Future<String?> _streamingReturn = _finishStreamingAuth();

/// Completes a streaming sign-in when the URL is a provider's return
/// (?spotify=pending&code=...). Returns the message to show, if any.
Future<String?> _finishStreamingAuth() async {
  final params = Uri.base.queryParameters;
  for (final provider in StreamingProvider.values) {
    final status = params[provider.key];
    if (status == null) continue;

    updateUrlState(); // the code is single-use, so a refresh must not resend it
    if (status == 'pending') {
      try {
        await AuthService.completeStreamingAuth(provider.key, params['code'] ?? '', params['state'] ?? '');
        return '${provider.label} connected';
      } catch (_) {
      }
    }
    return '${provider.label} connection failed';
  }
  return null;
}

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  KurlUser? _user;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _loadProfile();
  }

  Future<void> _loadProfile() async {
    final returnMessage = await _streamingReturn;

    final verifyToken = Uri.base.queryParameters['verify'];
    if (verifyToken != null) {
      try {
        await AuthService.verifyEmail(verifyToken);
      } catch (_) {
      }
    }

    final user = await AuthService.getProfile();
    if (mounted) {
      setState(() {
        _user = user;
        _loading = false;
      });
      if (returnMessage != null) showToast(context, returnMessage);
    }
  }

  Future<void> _logout() async {
    await AuthService.logout();
    if (mounted) setState(() => _user = null);
  }

  @override
  Widget build(BuildContext context) {
    final resetToken = Uri.base.queryParameters['reset'];

    return Scaffold(
      backgroundColor: const Color(0xFF0A0A0A),
      body: SafeArea(
        child: _loading
            ? const Center(
                child: CircularProgressIndicator(color: Color(0xFF555555), strokeWidth: 2),
              )
            : resetToken != null
                ? ResetPasswordForm(
                    token: resetToken,
                    onDone: (user) => setState(() => _user = user),
                  )
                : _user == null
                    ? AuthForm(onAuthenticated: (user) => setState(() => _user = user))
                    : ProfileView(
                        user: _user!,
                        onUpdated: (user) => setState(() => _user = user),
                        onLogout: _logout,
                      ),
      ),
    );
  }
}
