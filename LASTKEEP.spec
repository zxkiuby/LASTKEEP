# -*- mode: python ; coding: utf-8 -*-
# PyInstaller : build « onedir » fenêtré (aucune console) de LASTKEEP.
#   pyinstaller --noconfirm --clean --distpath build\pyi --workpath build\work LASTKEEP.spec
# Résultat : build\pyi\LASTKEEP\LASTKEEP.exe (+ dossier _internal avec Python, pygame, numpy, Sprites).
#
# Choix :
#  - onedir (pas onefile) : démarrage instantané, pas d'extraction temporaire à chaque lancement,
#    moins de faux positifs antivirus, et l'installateur compresse déjà l'ensemble.
#  - console=False : aucune fenêtre CMD. Les erreurs vont dans le journal (diagnostics.py).
#  - upx=False : UPX provoque des faux positifs antivirus pour un gain de taille négligeable.
#  - numpy est INDISPENSABLE (audio.py synthétise tous les sons avec) : ne pas l'exclure.
#  - Sprites/ (images) et Music/ (menu, battle, boss) sont les ressources externes (sons, musique et polices de repli sont générés
#    ou fournis par pygame ; les polices système sont cherchées à l'exécution avec repli).

a = Analysis(
    ['main.py'],
    pathex=['.'],
    binaries=[],
    datas=[('Sprites', 'Sprites'), ('Music', 'Music')],
    hiddenimports=['numpy'],
    hookspath=[],
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'scipy', 'pandas', 'PIL', 'IPython', 'pytest',
              'setuptools', 'pip', 'distutils'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='LASTKEEP',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,                       # mode GUI : pas de console Python / CMD
    icon='assets/lastkeep.ico',
    version='installer/version_info.txt',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='LASTKEEP',
)
