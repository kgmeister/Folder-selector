import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';

const _channel = MethodChannel('folder_selector/actions');

/// Shows the system folder chooser. Returns null if the user cancels.
Future<String?> chooseDirectory() =>
    FilePicker.platform.getDirectoryPath(dialogTitle: 'Choose the parent folder');

/// On Android, makes sure the app may list folders on shared storage.
/// On other platforms there is nothing to ask for.
Future<bool> ensureStorageAccess(BuildContext context) async {
  if (!Platform.isAndroid) return true;
  if (await Permission.manageExternalStorage.isGranted) return true;
  if (await Permission.storage.isGranted) return true;
  if (!context.mounted) return false;

  final proceed = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      icon: const Icon(Icons.folder_shared_outlined),
      title: const Text('Allow folder access'),
      content: const Text(
        'To look inside your folders, Folder Selector needs permission to read '
        'your files.\n\nOn newer phones Android opens a settings page: switch on '
        '"Allow access to manage all files", then come back.',
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(ctx, false),
          child: const Text('Not now'),
        ),
        FilledButton(
          onPressed: () => Navigator.pop(ctx, true),
          child: const Text('Continue'),
        ),
      ],
    ),
  );
  if (proceed != true) return false;

  if ((await Permission.manageExternalStorage.request()).isGranted) return true;
  // Android 10 and older use the classic storage permission instead.
  return (await Permission.storage.request()).isGranted;
}

/// Opens the folder in the platform's file manager. Returns false if that
/// was not possible.
Future<bool> openFolder(String path) async {
  if (!Directory(path).existsSync()) return false;
  try {
    if (Platform.isAndroid) {
      return await _channel.invokeMethod<bool>('openFolder', {'path': path}) ??
          false;
    }
    final String command;
    if (Platform.isWindows) {
      command = 'explorer.exe';
    } else if (Platform.isMacOS) {
      command = 'open';
    } else {
      command = 'xdg-open';
    }
    await Process.start(command, [path], mode: ProcessStartMode.detached);
    return true;
  } catch (_) {
    return false;
  }
}

Future<void> copyToClipboard(String text) =>
    Clipboard.setData(ClipboardData(text: text));

/// Opens a web page in the default browser.
Future<bool> openUrl(String url) async {
  try {
    if (Platform.isAndroid) {
      return await _channel.invokeMethod<bool>('openUrl', {'url': url}) ??
          false;
    }
    if (Platform.isWindows) {
      await Process.start('rundll32', ['url.dll,FileProtocolHandler', url],
          mode: ProcessStartMode.detached);
    } else if (Platform.isMacOS) {
      await Process.start('open', [url], mode: ProcessStartMode.detached);
    } else {
      await Process.start('xdg-open', [url], mode: ProcessStartMode.detached);
    }
    return true;
  } catch (_) {
    return false;
  }
}
