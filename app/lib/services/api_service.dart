import 'dart:convert';
import 'dart:developer' as developer;
import 'package:http/http.dart' as http;
import 'package:kurl/app/config.dart';
import 'package:kurl/models/kurl_result.dart';
import 'package:kurl/services/api_base.dart';
import 'package:kurl/services/api_exception.dart';
import 'package:kurl/services/auth_service.dart';

class ApiService {
  static Future<KurlResult> kurl(
    String url,
    String targetPlatform, {
    bool noCache = false,
    bool saveHistory = true,
  }) async {
    final base = await resolveApiBase();
    final endpoint = '$base/api/kurl';
    developer.log('POST $endpoint [$targetPlatform] $url no_cache=$noCache', name: 'kurl.api');

    // Optional -- kurling works identically with or without a session. A
    // token, if present, only opts the result into the user's history.
    final token = await AuthService.getToken();

    final response = await http.post(
      Uri.parse(endpoint),
      headers: {
        'Content-Type': 'application/json',
        if (token != null) 'Authorization': 'Bearer $token',
        if (apiClientToken.isNotEmpty) 'X-Client-Token': apiClientToken,
      },
      body: jsonEncode({
        'url': url,
        'target_platform': targetPlatform,
        if (noCache) 'no_cache': true,
        if (!saveHistory) 'save_history': false,
      }),
    );

    developer.log(
      '<- ${response.statusCode} ${response.body}',
      name: 'kurl.api',
    );

    final json = jsonDecode(response.body);

    if (response.statusCode != 200 || json['status'] == 'error') {
      throw ApiException(
        code: json['code'] as String? ?? 'INTERNAL_ERROR',
        message: json['message'] as String? ?? json['detail'] as String? ?? 'Request failed',
        status: response.statusCode,
      );
    }

    final data = json['data'] as Map<String, dynamic>?;
    if (data == null) {
      throw ApiException(
        code: 'INVALID_RESPONSE',
        message: 'Invalid response from server',
        status: response.statusCode,
      );
    }

    return KurlResult.fromJson(data);
  }
}
