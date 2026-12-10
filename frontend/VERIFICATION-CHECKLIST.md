# ✅ PWA & Notifications - Verification Checklist

## 🔧 Manual Testing Guide

### **Prerequisites**
- ✅ Dev server running: `npm run dev`
- ✅ Backend running (optional for full test)
- ✅ Modern browser (Chrome, Edge, Safari, Firefox)

---

## 📱 PWA Installation Verification

### **Desktop (Chrome/Edge)**

1. **Open Application**
   - Navigate to: http://localhost:5174
   - Wait for page to load completely

2. **Check Install Prompt**
   - Wait 10 seconds
   - Install banner should slide in from bottom-left
   - Banner shows: "Install KLE Exams"
   - Has "Install App" and "Not Now" buttons

3. **Install via Address Bar**
   - Look for install icon (⊕) in address bar
   - Click icon → "Install KLE Exams" dialog appears
   - Click "Install"
   - New standalone window opens

4. **Verify Installed App**
   - Window has custom title bar (no browser tabs)
   - Theme color (#C8102E) visible
   - App appears in Start Menu (Windows) or Applications (Mac)
   - Can pin to taskbar

5. **Check Service Worker**
   - Open Chrome DevTools → Application → Service Workers
   - Should show: "activated and is running"
   - Scope: /
   - Source: sw.js

6. **Check Manifest**
   - DevTools → Application → Manifest
   - Name: "KLE Tech Exam Management (ISA)"
   - Short name: "KLE Exams"
   - Theme color: #C8102E
   - Icons: 192x192 and 512x512 ✓
   - Shortcuts: Student Portal, Faculty Portal ✓

---

### **Mobile (Android)**

1. **Open in Chrome**
   - Navigate to: http://YOUR_IP:5174
   - Login to any portal

2. **Install App**
   - Look for "Install app" banner at bottom
   - OR: Menu (⋮) → "Install app"
   - Tap "Install" / "Add"

3. **Verify Installation**
   - App icon appears on home screen
   - Tap icon → Opens full-screen (no browser bars)
   - Splash screen shows KLE branding
   - Portrait orientation locked

4. **Long-Press Icon**
   - Shows app shortcuts:
     - Student Portal
     - Faculty Portal

---

### **Mobile (iOS 16.4+)**

1. **Open in Safari**
   - Navigate to: http://YOUR_IP:5174
   - Must use Safari (not Chrome)

2. **Install App**
   - Tap Share button (□↑)
   - Scroll down → "Add to Home Screen"
   - Edit name if desired → "Add"

3. **Verify Installation**
   - App icon on home screen
   - Opens full-screen
   - Status bar styled correctly

---

## 🔔 Notification System Verification

### **Toast Notifications**

1. **Test Info Notification** (Blue)
   - Open browser console
   - Run:
     ```javascript
     window.dispatchEvent(new CustomEvent('test-notification', {
       detail: { type: 'info', title: 'Test Info', message: 'This is an info notification' }
     }))
     ```
   - Should slide in from right
   - Blue background
   - Auto-dismisses in 5 seconds

2. **Test Success Notification** (Green)
   ```javascript
   // Temporarily add to any component:
   const { addNotification } = useNotifications();
   addNotification({
     type: 'success',
     title: 'Timetable Published',
     message: 'All students notified successfully'
   });
   ```

3. **Test Warning Notification** (Yellow)
   - Type: 'warning'
   - Should show yellow background

4. **Test Error Notification** (RED with glow) ⚠️
   ```javascript
   const { addNotification } = useNotifications();
   addNotification({
     type: 'error',
     title: 'Failed to Save',
     message: 'Connection error. Please try again.',
     duration: 10000 // Optional: longer display
   });
   ```
   - **MUST HAVE:**
     - ✅ RED background (#C8102E)
     - ✅ Glowing shadow effect
     - ✅ Pulsing icon animation
     - ✅ 8-second duration (not 5)
     - ✅ Slide-in from right

5. **Test Multiple Toasts**
   - Trigger 3-4 notifications quickly
   - Should stack vertically
   - Each dismisses independently

6. **Test Manual Dismiss**
   - Click X button on toast
   - Should slide out and disappear

---

### **Push Notifications**

1. **Permission Prompt**
   - Login to any portal
   - Wait 3 seconds
   - Prompt should appear: "Enable push notifications?"
   - Click "Enable"
   - Browser requests permission
   - Grant permission

2. **Notification Bell**
   - Look in header (next to user avatar)
   - Bell icon should be visible
   - If unread notifications exist → Red badge with count
   - Badge should pulse

3. **Test Browser Notification** (Backend Required)
   - Backend sends push via Web Push API
   - Notification appears even if app closed
   - Shows app icon and message
   - Click notification → Opens app

4. **Test Vibration** (Mobile Only)
   - Receive notification on phone
   - Should vibrate: 200ms, pause, 100ms, pause, 200ms

---

## 🌐 Offline Mode Verification

1. **Load App Online**
   - Open app in browser
   - Navigate to dashboard

2. **Go Offline**
   - Chrome DevTools → Network → Offline
   - Or: Airplane mode on mobile

3. **Reload Page**
   - UI should load from cache
   - Static assets (CSS, JS, fonts) work
   - Icons and images display

4. **Try API Call**
   - Should fail (expected)
   - App shows connection error

5. **Go Back Online**
   - Uncheck "Offline"
   - Reload page
   - Everything works normally

---

## ⚡ Performance Verification

### **First Load**
1. Open Chrome DevTools → Network
2. Clear cache (Hard reload: Ctrl+Shift+R)
3. Reload page
4. Check load time: Should be < 2 seconds

### **Cached Load**
1. Reload page normally (Ctrl+R)
2. Check load time: Should be < 300ms
3. Most assets from "(service worker)"

### **Bundle Size**
1. Build production: `npm run build`
2. Check output:
   - Main JS: ~446 KB gzipped
   - CSS: ~64 KB gzipped
   - Total precache: ~1 MB

---

## 🔐 Security Verification

1. **HTTPS Requirement**
   - PWA features only work on:
     - https:// (production)
     - localhost (development)
   - Test on http://IP:5174 → Some features limited

2. **Permissions**
   - Notification permission required
   - User can deny → App still works
   - User can revoke in browser settings

3. **Service Worker Scope**
   - Limited to same origin
   - Cannot access other domains

---

## 🎨 Visual Verification

### **Desktop App**
- [ ] Custom title bar (no browser UI)
- [ ] Window icon shows app icon
- [ ] Theme color (#C8102E) in window chrome
- [ ] Standalone window mode
- [ ] Proper app name in taskbar

### **Mobile App**
- [ ] Home screen icon displays correctly
- [ ] Splash screen shows during launch
- [ ] Full-screen mode (no browser bars)
- [ ] Portrait orientation locked
- [ ] Status bar styled (#C8102E)

### **Notifications**
- [ ] Toasts slide in smoothly from right
- [ ] RED errors have glow + pulse effect
- [ ] Bell icon visible and clickable
- [ ] Badge shows correct count
- [ ] Browser notifications show app icon

---

## 🧪 Cross-Browser Testing

### **Chrome/Edge (Chromium)**
- [ ] PWA installs correctly
- [ ] Service worker activates
- [ ] Push notifications work
- [ ] Offline mode works

### **Safari (macOS 14+ / iOS 16.4+)**
- [ ] Add to Home Screen works
- [ ] Standalone mode
- [ ] Push notifications (iOS 16.4+)
- [ ] Limited badge support (expected)

### **Firefox**
- [ ] App works in browser
- [ ] No install option (expected)
- [ ] Push notifications work
- [ ] Service worker works

---

## 🐛 Common Issues & Solutions

### **Install button not appearing?**
- ✅ Check HTTPS or localhost
- ✅ Clear browser cache
- ✅ Update Chrome/Edge to latest
- ✅ Check if already installed

### **Service worker not registering?**
- ✅ Check browser console for errors
- ✅ Verify sw.js exists in public/
- ✅ Clear site data and reload

### **Notifications not showing?**
- ✅ Check browser permission
- ✅ Check Do Not Disturb settings
- ✅ Verify notification permission granted

### **Offline mode not working?**
- ✅ Service worker must activate first
- ✅ Visit pages while online first
- ✅ Check Application → Cache Storage

---

## ✅ Sign-Off Checklist

Before marking as complete, verify:

- [ ] PWA installs on desktop (Windows/Mac/Linux)
- [ ] PWA installs on mobile (Android/iOS)
- [ ] Install prompt appears and works
- [ ] Service worker activates
- [ ] Manifest validates
- [ ] All 4 toast types work (info, success, warning, **error**)
- [ ] RED error alerts have glow + pulse
- [ ] Push notification permission prompt works
- [ ] Notification bell displays
- [ ] Browser notifications work
- [ ] Offline mode caches UI
- [ ] Production build succeeds
- [ ] No console errors
- [ ] Mobile responsive
- [ ] App shortcuts work

---

## 📊 Expected Results

### **Build Output**
```
✅ Build completed in ~12s
✅ Output: 446 KB gzipped
✅ Service worker: Generated
✅ Manifest: Valid
✅ 19 files precached
```

### **Service Worker Status**
```
✅ Status: activated
✅ Scope: /
✅ Update on reload: Enabled (dev)
```

### **Notification Test Results**
```
✅ Info: Blue, 5s
✅ Success: Green, 5s
✅ Warning: Yellow, 5s
✅ Error: RED with glow, 8s ⚠️
```

---

## 📸 Screenshots to Capture

1. Desktop install prompt
2. Installed app in Start Menu
3. Standalone app window
4. Mobile home screen icon
5. Each notification type (especially RED error)
6. Notification bell with badge
7. Push notification
8. Service worker status
9. Manifest in DevTools

---

**Verification Date:** ___________  
**Verified By:** ___________  
**Browser/Device:** ___________  
**Status:** ⬜ PASS / ⬜ FAIL  
**Notes:** ___________
