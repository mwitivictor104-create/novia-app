[app]
title = NOVIA
package.name = novia
package.domain = org.novia
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json
version = 1.1
requirements = python3==3.11.5,hostpython3==3.11.5,kivy==2.3.0,openssl,certifi
orientation = portrait
fullscreen = 0
icon.filename = %(source.dir)s/icon.png
android.permissions = INTERNET
android.api = 33
android.minapi = 24
android.ndk = 25b
android.archs = arm64-v8a
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 0
