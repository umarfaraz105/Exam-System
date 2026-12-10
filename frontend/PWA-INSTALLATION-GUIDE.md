# PWA Installation Guide - KLE Exam Management System

## 🚀 Progressive Web App (PWA) Features

This app is a fully-featured PWA that can be installed on:
- ✅ **Desktop** (Windows, macOS, Linux, Chrome OS)
- ✅ **Mobile** (Android, iOS 16.4+)
- ✅ **Tablets** (iPad, Android tablets)

### Benefits of Installing:
- 🏠 **Home screen icon** - Launch like a native app
- 🚀 **Faster loading** - Cached assets load instantly
- 📱 **Full-screen mode** - No browser UI clutter
- 🔔 **Push notifications** - Real-time exam alerts
- 📡 **Offline support** - Works without internet (limited)
- 🎯 **App shortcuts** - Quick access to Student/Faculty portals

---

## 📱 Installation Instructions

### **Android (Chrome/Edge)**

1. Open the app in Chrome or Edge
2. Look for the **"Install app"** banner at the bottom
3. Tap **"Install"** or **"Add to Home Screen"**
4. OR: Tap the menu (⋮) → **"Install app"** or **"Add to Home Screen"**
5. Confirm installation
6. Find the **"KLE Exams"** icon on your home screen

**Alternative Method:**
- Tap menu (⋮) → **"Add to Home screen"**
- Edit the name if desired → Tap **"Add"**

---

### **iOS (Safari - iOS 16.4+)**

1. Open the app in **Safari** (not Chrome)
2. Tap the **Share button** (□ with arrow)
3. Scroll down and tap **"Add to Home Screen"**
4. Edit the name to "KLE Exams" if needed
5. Tap **"Add"** in the top right
6. Find the app icon on your home screen

**Note:** 
- iOS only allows PWA installation from Safari
- Requires iOS 16.4 or later for full PWA features
- Earlier versions work but with limited functionality

---

### **Windows Desktop (Chrome/Edge)**

#### Method 1: Install Prompt
1. Open the app in Chrome or Edge
2. Wait 10 seconds for the install prompt to appear
3. Click **"Install App"** in the prompt
4. The app opens in its own window

#### Method 2: Browser Menu
1. Click the **install icon** (⊕) in the address bar
2. OR: Click menu (⋮) → **"Install KLE Exams..."**
3. Click **"Install"** in the popup
4. Find the app in Start Menu or Desktop

#### Method 3: Create Desktop Shortcut
1. Click menu (⋮) → **"More tools"** → **"Create shortcut"**
2. Check **"Open as window"**
3. Click **"Create"**

**After Installation:**
- Find app in Start Menu: Search "KLE Exams"
- Pin to Taskbar: Right-click icon → "Pin to taskbar"
- Desktop shortcut: Drag from Start Menu to Desktop

---

### **macOS Desktop (Chrome/Edge)**

#### Safari (macOS Sonoma 14.0+):
1. Open in Safari
2. File → **"Add to Dock"**
3. The app appears in your Dock

#### Chrome/Edge:
1. Click the **install icon** (⊕) in address bar
2. OR: Chrome menu → **"Install KLE Exams..."**
3. Click **"Install"**
4. Find in Applications folder or Launchpad

---

### **Linux Desktop (Chrome/Chromium)**

1. Click the **install icon** (⊕) in address bar
2. OR: Menu (⋮) → **"Install KLE Exams..."**
3. Click **"Install"**
4. Find in application menu

---

## 🔧 Verifying Installation

### Check if App is Installed:

**Desktop:**
- Look for dedicated app window (no browser tabs)
- Check Start Menu / Applications folder
- Standalone window with custom title bar

**Mobile:**
- Find app icon on home screen
- Opens in full-screen mode (no browser UI)
- Splash screen shows KLE logo

---

## 🎯 App Shortcuts

After installation, **right-click** (desktop) or **long-press** (mobile) the app icon for quick shortcuts:

- **Student Portal** - View exam schedule
- **Faculty Portal** - View duty roster

---

## 🔔 Enable Push Notifications

After installation:

1. Open the installed app
2. Wait 3 seconds for notification permission prompt
3. Click **"Enable"** to allow notifications
4. You'll receive real-time alerts for:
   - Exam reminders (evening before & 2 hours before)
   - Duty assignments
   - Schedule changes
   - Important announcements

---

## 🛠️ Troubleshooting

### "Install" button not appearing?

**Desktop:**
- Use HTTPS (not HTTP) - PWA requires secure connection
- Clear browser cache and reload
- Try incognito/private mode
- Update Chrome/Edge to latest version
- Check if already installed (look in browser apps list)

**Android:**
- Clear Chrome app cache
- Try Chrome Beta or Edge
- Ensure Android WebView is updated

**iOS:**
- Must use Safari (not Chrome)
- Requires iOS 16.4+ for full PWA features
- Try clearing Safari cache

---

### App not working offline?

- First load requires internet connection
- Offline mode has limited functionality
- API calls need internet connection
- Static assets (UI) work offline

---

### Notifications not working?

1. Check browser/system notification permissions
2. Click the bell icon in app header
3. Follow the "Enable notifications" prompt
4. Check Do Not Disturb settings (mobile)
5. Ensure the app is running in background

---

### How to uninstall?

**Desktop:**
- **Windows:** Settings → Apps → KLE Exams → Uninstall
- **macOS:** Drag app to Trash from Applications
- **Chrome:** chrome://apps → Right-click → Remove

**Mobile:**
- **Android:** Long-press icon → Uninstall
- **iOS:** Long-press icon → Remove App

---

## 📊 Browser Compatibility

| Browser | Desktop | Mobile | Features |
|---------|---------|--------|----------|
| Chrome | ✅ Full | ✅ Full | All features |
| Edge | ✅ Full | ✅ Full | All features |
| Safari | ✅ Partial (macOS 14+) | ✅ Full (iOS 16.4+) | Limited shortcuts |
| Firefox | ❌ No install | ❌ No install | Web only |
| Opera | ✅ Full | ✅ Full | All features |

---

## 🎨 App Details

- **Name:** KLE Tech Exam Management (ISA)
- **Short Name:** KLE Exams
- **Theme Color:** #C8102E (KLE Red)
- **Display Mode:** Standalone
- **Orientation:** Portrait (mobile)
- **Categories:** Education, Productivity

---

## 🔐 Security & Privacy

- **HTTPS Required:** App only works over secure connections
- **Offline Cache:** UI assets cached locally for performance
- **API Calls:** Always use live backend (not cached)
- **Notifications:** Encrypted push via browser APIs
- **Data Storage:** Local storage for settings only

---

## 📞 Support

If you encounter installation issues:

1. Check this guide first
2. Try a different browser
3. Clear browser cache and try again
4. Contact IT support with:
   - Device type (phone/desktop)
   - Operating system version
   - Browser name and version
   - Screenshot of error (if any)

---

## ✨ Advanced: Manual Installation Check

Open browser console and check:

```javascript
// Check if app is installed
window.matchMedia('(display-mode: standalone)').matches
// Returns: true if installed, false if in browser

// Check if PWA is installable
window.addEventListener('beforeinstallprompt', (e) => {
  console.log('App can be installed');
});
```

---

**Last Updated:** December 2026  
**Version:** 2.0  
**Supported Platforms:** All major browsers and operating systems
