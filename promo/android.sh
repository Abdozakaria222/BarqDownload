#!/bin/bash
# Runs inside the Android emulator step: Arabic, the app, then the pictures.
set -x
adb root; sleep 3
adb shell setprop persist.sys.locale ar-EG
adb shell "stop; sleep 2; start"
sleep 10; adb wait-for-device
for i in $(seq 1 60); do [ "$(adb shell getprop sys.boot_completed | tr -d '\r')" = "1" ] && break; sleep 3; done
sleep 15
adb shell settings put global window_animation_scale 0
adb shell settings put global transition_animation_scale 0
adb shell settings put global animator_duration_scale 0
adb install -r -g app.apk || adb install -r app.apk
python3 promo/android.py out/android || true
adb shell getprop persist.sys.locale > out/android/locale.txt
adb logcat -d -t 400 > out/android/logcat.txt || true
