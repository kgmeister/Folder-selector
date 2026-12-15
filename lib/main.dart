import 'package:flutter/material.dart';

import 'home_page.dart';

void main() => runApp(const FolderSelectorApp());

class FolderSelectorApp extends StatelessWidget {
  const FolderSelectorApp({super.key});

  static const _seed = Color(0xFFE8661E); // fox orange

  ThemeData _theme(Brightness brightness) => ThemeData(
        useMaterial3: true,
        colorScheme:
            ColorScheme.fromSeed(seedColor: _seed, brightness: brightness),
      );

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Folder Selector',
      debugShowCheckedModeBanner: false,
      theme: _theme(Brightness.light),
      darkTheme: _theme(Brightness.dark),
      home: const HomePage(),
    );
  }
}
