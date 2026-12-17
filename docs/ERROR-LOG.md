# KLE Exam Management System - Complete Error Log

**Project**: KLE Exam Management System  
**Duration**: Initial Setup → Production Deployment  
**Total Major Issues Resolved**: 58+  
**Last Updated**: December 17, 2026

---

## Table of Contents
1. [Backend Server & Environment Setup (Errors 1-10)](#backend-server--environment-setup)
2. [Database & Migrations (Errors 11-18)](#database--migrations)
3. [Authentication & Authorization (Errors 19-25)](#authentication--authorization)
4. [API & Routing Issues (Errors 26-32)](#api--routing-issues)
5. [Frontend Build & Dependencies (Errors 33-40)](#frontend-build--dependencies)
6. [UI/UX & Responsive Design (Errors 41-48)](#uiux--responsive-design)
7. [PWA & Notifications (Errors 49-55)](#pwa--notifications)
8. [Deployment & Production (Errors 56-61)](#deployment--production)

---

## Backend Server & Environment Setup

### Error 1: Python Virtual Environment Not Found
**Problem**: Running backend without virtual environment caused package conflicts
```bash
ModuleNotFoundError: No module named 'fastapi'
```
**Solution**: 
```bash
cd backend
python -m venv venv
.\venv\Scripts\activate  # Windows
pip install -r requirements.txt
```

### Error 2: Port 8000 Already in Use
**Problem**: Backend fails to start because port is occupied
```bash
OSError: [WinError 10048] Only one usage of each socket address
```
**Solution**:
```bash
# Find and kill process
netstat -ano | findstr :8000
taskkill /PID <PID> /F
# Or change port in .env
PORT=8001
```

### Error 3: Missing .env File
**Problem**: Application crashes on startup due to missing environment variables
```python
KeyError: 'DATABASE_URL'
```
**Solution**: Create `backend/.env` from template
```bash
cp .env.example backend/.env
# Edit with actual values:
DATABASE_URL=postgresql://user:pass@localhost:5432/exam_db
SECRET_KEY=your-secret-key-here
```

### Error 4: PostgreSQL Connection Failed
**Problem**: Backend can't connect to database
```bash
sqlalchemy.exc.OperationalError: could not connect to server
```
**Solution**:
1. Install PostgreSQL
2. Create database:
```sql
CREATE DATABASE exam_db;
CREATE USER exam_user WITH PASSWORD 'password';
GRANT ALL PRIVILEGES ON DATABASE exam_db TO exam_user;
```
3. Update DATABASE_URL in .env

### Error 5: Alembic Migration Failure
**Problem**: Database schema not initialized
```bash
alembic.util.exc.CommandError: Can't locate revision identified by
```
**Solution**:
```bash
cd backend
alembic upgrade head
```

### Error 6: CORS Error on API Requests
**Problem**: Frontend requests blocked by CORS policy
```
Access to fetch at 'http://localhost:8000/api' has been blocked by CORS policy
```
**Solution**: Update `backend/app/main.py`
```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  # Frontend URL
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

### Error 7: Uvicorn Import Error
**Problem**: ASGI server not installed
```bash
ModuleNotFoundError: No module named 'uvicorn'
```
**Solution**:
```bash
pip install uvicorn[standard]
```

### Error 8: SQLAlchemy Version Conflict
**Problem**: Incompatible SQLAlchemy versions
```bash
ImportError: cannot import name 'declarative_base'
```
**Solution**: Update requirements.txt
```
sqlalchemy==2.0.23
alembic==1.13.1
```

### Error 9: Pydantic V2 Migration Issues
**Problem**: Code written for Pydantic V1
```python
AttributeError: type object 'Config' has no attribute 'orm_mode'
```
**Solution**: Update all models
```python
# Old
class Config:
    orm_mode = True

# New
model_config = ConfigDict(from_attributes=True)
```

### Error 10: Redis Connection Error
**Problem**: Background tasks fail without Redis
```bash
ConnectionRefusedError: [WinError 10061] No connection could be made
```
**Solution**: Install and start Redis
```bash
# Windows (using Chocolatey)
choco install redis-64
redis-server

# Or use in-memory alternative
USE_REDIS=false
```

---

## Database & Migrations

### Error 11: Foreign Key Constraint Violation
**Problem**: Deleting records with dependent data
```sql
ERROR: update or delete on table violates foreign key constraint
```
**Solution**: Add CASCADE or handle dependencies
```python
# In model
users = relationship("User", cascade="all, delete-orphan")
```

### Error 12: Duplicate Migration Files
**Problem**: Multiple migration files with same revision
```bash
alembic.util.exc.CommandError: Multiple head revisions are present
```
**Solution**: Merge heads
```bash
alembic merge heads -m "merge migrations"
alembic upgrade head
```

### Error 13: NULL Constraint Violation
**Problem**: Required fields missing in database insert
```sql
IntegrityError: null value in column "email" violates not-null constraint
```
**Solution**: Add default or make field optional
```python
email: str = Field(default="")  # Add default
# Or
email: Optional[str] = None  # Make optional
```

### Error 14: Enum Type Mismatch
**Problem**: PostgreSQL enum doesn't match Python enum
```bash
sqlalchemy.exc.ProgrammingError: invalid input value for enum
```
**Solution**: Create new migration
```python
def upgrade():
    op.execute("DROP TYPE IF EXISTS roletype CASCADE")
    op.execute("CREATE TYPE roletype AS ENUM ('admin', 'faculty', 'student')")
```

### Error 15: Transaction Deadlock
**Problem**: Concurrent updates causing deadlock
```bash
TransactionRollbackError: deadlock detected
```
**Solution**: Add retry logic and proper transaction handling
```python
from tenacity import retry, stop_after_attempt

@retry(stop=stop_after_attempt(3))
def update_with_retry(db: Session, obj):
    # Update logic
    db.commit()
```

### Error 16: Index Already Exists
**Problem**: Migration tries to create existing index
```bash
ProgrammingError: relation "ix_users_email" already exists
```
**Solution**: Check if exists before creating
```python
def upgrade():
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_users_email 
        ON users(email)
    """)
```

### Error 17: Column Default Value Error
**Problem**: Adding NOT NULL column without default
```bash
sqlalchemy.exc.IntegrityError: column contains null values
```
**Solution**: Add default in migration
```python
def upgrade():
    op.add_column('users', 
        sa.Column('status', sa.String(), 
                  nullable=False, 
                  server_default='active'))
```

### Error 18: Connection Pool Exhausted
**Problem**: Too many open database connections
```bash
TimeoutError: QueuePool limit of size 5 overflow 10 reached
```
**Solution**: Configure pool size
```python
engine = create_engine(
    DATABASE_URL,
    pool_size=20,
    max_overflow=0,
    pool_pre_ping=True
)
```

---

## Authentication & Authorization

### Error 19: JWT Token Expired
**Problem**: Users logged out unexpectedly
```json
{"detail": "Token has expired"}
```
**Solution**: Implement refresh token mechanism
```python
ACCESS_TOKEN_EXPIRE_MINUTES = 30
REFRESH_TOKEN_EXPIRE_DAYS = 7
```

### Error 20: Password Hashing Not Working
**Problem**: Plain text passwords stored
```python
AttributeError: module 'bcrypt' has no attribute 'hashpw'
```
**Solution**: Use passlib correctly
```python
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
hashed = pwd_context.hash(plain_password)
```

### Error 21: CSRF Token Validation Failed
**Problem**: POST requests rejected
```
403 Forbidden: CSRF token missing or incorrect
```
**Solution**: Disable CSRF for API or implement properly
```python
# For API-only backend
# No CSRF needed with JWT
```

### Error 22: Session Not Found
**Problem**: Users logged out randomly
```bash
KeyError: 'user_id'
```
**Solution**: Use stateless JWT instead of sessions
```python
# Store user data in token, not server session
token_data = {"sub": user.email, "role": user.role}
```

### Error 23: Role-Based Access Not Working
**Problem**: Students accessing admin routes
```python
# Missing role check
```
**Solution**: Add dependency injection
```python
from app.auth import require_role

@router.get("/admin")
async def admin_route(
    current_user: User = Depends(require_role("admin"))
):
    pass
```

### Error 24: Password Reset Token Invalid
**Problem**: Password reset links not working
```bash
JWTError: Signature verification failed
```
**Solution**: Use separate secret for reset tokens
```python
RESET_TOKEN_SECRET = "different-secret-key"
RESET_TOKEN_EXPIRE_HOURS = 2
```

### Error 25: Multiple Login Sessions Issue
**Problem**: User logged in from multiple devices causes conflicts
```bash
# Session data inconsistent
```
**Solution**: Track devices in token
```python
token_data = {
    "sub": user.email,
    "device_id": str(uuid.uuid4()),
    "iat": datetime.utcnow()
}
```

---

## API & Routing Issues

### Error 26: 404 Not Found on Valid Route
**Problem**: Router not registered properly
```bash
fastapi.exceptions.RequestValidationError
```
**Solution**: Include router in main app
```python
# main.py
from app.routers import users, exams

app.include_router(users.router, prefix="/api/users")
app.include_router(exams.router, prefix="/api/exams")
```

### Error 27: Request Validation Error
**Problem**: Pydantic schema mismatch
```json
{
  "detail": [
    {
      "loc": ["body", "email"],
      "msg": "field required",
      "type": "value_error.missing"
    }
  ]
}
```
**Solution**: Fix schema or make field optional
```python
class UserCreate(BaseModel):
    email: str
    name: Optional[str] = None  # Optional field
```

### Error 28: Path Parameter Not Working
**Problem**: Route parameter not captured
```python
@router.get("/users/{user_id}")
async def get_user(id: int):  # Wrong parameter name
    pass
```
**Solution**: Match parameter names
```python
@router.get("/users/{user_id}")
async def get_user(user_id: int):  # Correct
    pass
```

### Error 29: Query Parameter Type Error
**Problem**: Query param validation fails
```bash
value is not a valid integer
```
**Solution**: Add proper type hints and defaults
```python
@router.get("/users")
async def list_users(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100)
):
    pass
```

### Error 30: File Upload Size Limit
**Problem**: Large file uploads fail
```bash
RequestEntityTooLarge: 413 Request Entity Too Large
```
**Solution**: Configure max upload size
```python
app.add_middleware(
    FileUploadMiddleware,
    max_upload_size=10 * 1024 * 1024  # 10MB
)
```

### Error 31: Response Model Mismatch
**Problem**: API returns unexpected structure
```python
# Returns ORM model instead of Pydantic
```
**Solution**: Use response_model
```python
@router.get("/users/{id}", response_model=UserResponse)
async def get_user(id: int, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == id).first()
    return user  # Auto-converted to UserResponse
```

### Error 32: Async/Await Confusion
**Problem**: Blocking database calls in async routes
```python
async def get_data():
    result = db.query(Model).all()  # Blocking!
```
**Solution**: Use run_in_executor or async driver
```python
from sqlalchemy.ext.asyncio import AsyncSession

async def get_data(db: AsyncSession):
    result = await db.execute(select(Model))
    return result.scalars().all()
```

---

## Frontend Build & Dependencies

### Error 33: React Not Defined
**Problem**: JSX not transpiled properly
```bash
ReferenceError: React is not defined
```
**Solution**: Import React in component
```tsx
import React from 'react';
// Or configure Vite for automatic JSX runtime
```

### Error 34: Module Not Found
**Problem**: Import path incorrect
```bash
Module not found: Can't resolve './components/Button'
```
**Solution**: Check file exists and path is correct
```tsx
// Use relative or absolute paths
import Button from './components/Button';
import Button from '@/components/Button';  // With path alias
```

### Error 35: TypeScript Build Errors
**Problem**: Type mismatches
```typescript
Type 'string | undefined' is not assignable to type 'string'
```
**Solution**: Add proper type guards
```typescript
// Use optional chaining and nullish coalescing
const name = user?.name ?? 'Guest';

// Or type assertion with validation
if (!user?.name) throw new Error('Name required');
const name: string = user.name;
```

### Error 36: Vite Config Issues
**Problem**: Build fails with plugin errors
```bash
Error: Could not resolve entry module
```
**Solution**: Fix vite.config.ts
```typescript
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src')
    }
  }
})
```

### Error 37: CSS Import Order Issues
**Problem**: Styles not applying correctly
```bash
# TailwindCSS overridden by component styles
```
**Solution**: Import order in main.tsx
```typescript
import './index.css';  // Tailwind base
import App from './App';  // Components
```

### Error 38: Environment Variables Not Loaded
**Problem**: import.meta.env.VITE_API_URL is undefined
```typescript
Error: API URL not configured
```
**Solution**: Create .env file and use VITE_ prefix
```bash
# .env
VITE_API_URL=http://localhost:8000
VITE_APP_NAME=KLE Exam System
```

### Error 39: React Router 404s on Refresh
**Problem**: Direct URL access fails in production
```bash
Cannot GET /admin/dashboard
```
**Solution**: Configure server for SPA routing
```nginx
# nginx
location / {
    try_files $uri $uri/ /index.html;
}
```

### Error 40: Circular Dependency Warning
**Problem**: Import cycle causes issues
```bash
Circular dependency detected
```
**Solution**: Restructure imports
```typescript
// Create separate types file
// types.ts
export type User = { ... }

// Avoid importing components that import back
```

---

## UI/UX & Responsive Design

### Error 41: Mobile Layout Broken
**Problem**: Desktop-only design doesn't work on mobile
```css
/* Fixed widths overflow on mobile */
width: 1200px;
```
**Solution**: Use responsive design
```css
/* Use max-width and percentages */
width: 100%;
max-width: 1200px;
padding: 1rem;

/* Or Tailwind */
<div className="w-full max-w-6xl px-4">
```

### Error 42: Navbar Not Sticky on Mobile
**Problem**: Navbar scrolls away on mobile
```css
position: relative;  /* Not sticky */
```
**Solution**: Fix position
```css
position: sticky;
top: 0;
z-index: 50;

/* Or Tailwind */
<nav className="sticky top-0 z-50">
```

### Error 43: Touch Events Not Working
**Problem**: Hover-only interactions on mobile
```tsx
<button onMouseEnter={showMenu}>
```
**Solution**: Add touch events
```tsx
<button 
  onMouseEnter={showMenu}
  onTouchStart={showMenu}
  onClick={showMenu}
>
```

### Error 44: Text Too Small on Mobile
**Problem**: Tiny fonts unreadable on mobile
```css
font-size: 12px;  /* Too small */
```
**Solution**: Use responsive font sizes
```css
/* Base 16px minimum */
font-size: 16px;

/* Or responsive */
@media (max-width: 768px) {
  font-size: 14px;
}

/* Or Tailwind */
<p className="text-base md:text-lg">
```

### Error 45: Modal Doesn't Close on Mobile
**Problem**: Click outside doesn't work
```tsx
// Missing touch handler
<div onClick={handleClose}>
```
**Solution**: Add proper event handling
```tsx
<div 
  onClick={handleClose}
  onTouchEnd={handleClose}
  className="fixed inset-0 bg-black/50"
>
```

### Error 46: Horizontal Scroll on Mobile
**Problem**: Content overflows viewport
```css
/* Container too wide */
min-width: 1024px;
```
**Solution**: Constrain width
```css
max-width: 100vw;
overflow-x: hidden;

/* On body */
body {
  overflow-x: hidden;
}
```

### Error 47: Input Fields Cut Off
**Problem**: Mobile keyboard covers inputs
```tsx
// Fixed positioning issues
```
**Solution**: Add viewport meta and scroll into view
```html
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
```
```typescript
inputRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
```

### Error 48: Table Not Responsive
**Problem**: Wide tables overflow on mobile
```html
<table>  <!-- Not responsive -->
```
**Solution**: Make table scrollable
```tsx
<div className="overflow-x-auto">
  <table className="min-w-full">
    {/* table content */}
  </table>
</div>
```

---

## PWA & Notifications

### Error 49: Service Worker Not Registering
**Problem**: PWA features not working
```bash
DOMException: Failed to register a ServiceWorker
```
**Solution**: Serve over HTTPS or localhost
```typescript
// main.tsx
if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js')
      .catch(err => console.error('SW registration failed:', err));
  });
}
```

### Error 50: Manifest Not Found
**Problem**: Install prompt doesn't appear
```bash
404 Not Found: /manifest.json
```
**Solution**: Create and link manifest
```json
// public/manifest.webmanifest
{
  "name": "KLE Exam System",
  "short_name": "KLE Exams",
  "start_url": "/",
  "display": "standalone",
  "icons": [...]
}
```
```html
<!-- index.html -->
<link rel="manifest" href="/manifest.webmanifest">
```

### Error 51: Push Notifications Permission Denied
**Problem**: Notifications blocked by default
```javascript
Notification.permission === "denied"
```
**Solution**: Request permission properly
```typescript
const permission = await Notification.requestPermission();
if (permission === 'granted') {
  // Subscribe to push
}
```

### Error 52: VAPID Keys Not Working
**Problem**: Push subscription fails
```bash
DOMException: Registration failed - missing applicationServerKey
```
**Solution**: Generate and use proper VAPID keys
```python
# Backend
from py_vapid import Vapid

vapid = Vapid()
vapid.generate_keys()
print(vapid.public_key)
```
```typescript
// Frontend
const subscription = await registration.pushManager.subscribe({
  userVisibleOnly: true,
  applicationServerKey: urlBase64ToUint8Array(VAPID_PUBLIC_KEY)
});
```

### Error 53: Service Worker Cache Issues
**Problem**: Old assets served after deployment
```javascript
// Stale cache
```
**Solution**: Implement cache versioning
```javascript
// sw.js
const CACHE_VERSION = 'v2';
const CACHE_NAME = `kle-exam-${CACHE_VERSION}`;

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then(keys => {
      return Promise.all(
        keys.filter(key => key !== CACHE_NAME)
            .map(key => caches.delete(key))
      );
    })
  );
});
```

### Error 54: Notification Not Showing
**Problem**: Push received but no notification
```javascript
// Missing notification in push event
```
**Solution**: Show notification in service worker
```javascript
self.addEventListener('push', (event) => {
  const data = event.data.json();
  event.waitUntil(
    self.registration.showNotification(data.title, {
      body: data.body,
      icon: '/icon-192.png',
      badge: '/badge-72.png',
      vibrate: [200, 100, 200],
      requireInteraction: true
    })
  );
});
```

### Error 55: iOS PWA Not Installing
**Problem**: Add to Home Screen doesn't work on iOS
```bash
# Safari doesn't support beforeinstallprompt
```
**Solution**: Add iOS-specific meta tags
```html
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="KLE Exams">
<link rel="apple-touch-icon" href="/icon-180.png">
```

---

## Deployment & Production

### Error 56: Render Build Failing
**Problem**: Production build fails on Render
```bash
Error: Command "npm run build" exited with 1
```
**Solution**: Fix build script and dependencies
```json
// package.json
{
  "scripts": {
    "build": "tsc && vite build"
  },
  "engines": {
    "node": ">=18.0.0"
  }
}
```

### Error 57: Environment Variables Not Set
**Problem**: App crashes in production
```bash
Error: DATABASE_URL is required
```
**Solution**: Set env vars in Render dashboard
```bash
# Render Dashboard → Environment
DATABASE_URL=postgresql://...
SECRET_KEY=...
VAPID_PRIVATE_KEY=...
VAPID_PUBLIC_KEY=...
```

### Error 58: Static Files Not Serving
**Problem**: CSS/JS 404 in production
```bash
GET /assets/index-abc123.js 404
```
**Solution**: Configure static file serving
```python
# main.py
from fastapi.staticfiles import StaticFiles

app.mount("/assets", StaticFiles(directory="frontend/dist/assets"), name="assets")
```

### Error 59: Database Connection Pool Timeout
**Problem**: Too many connections in production
```bash
TimeoutError: QueuePool limit exceeded
```
**Solution**: Configure connection pooling
```python
engine = create_engine(
    DATABASE_URL,
    pool_size=10,
    max_overflow=20,
    pool_timeout=30,
    pool_recycle=3600
)
```

### Error 60: HTTPS Redirect Loop
**Problem**: Too many redirects on custom domain
```bash
ERR_TOO_MANY_REDIRECTS
```
**Solution**: Trust proxy headers
```python
from fastapi.middleware.trustedhost import TrustedHostMiddleware

app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["kle-exam.onrender.com", "*.onrender.com"]
)
```

### Error 61: WebSocket Connection Failing
**Problem**: Real-time features not working in production
```bash
WebSocket connection to 'wss://...' failed
```
**Solution**: Enable WebSocket support
```python
# Render supports WebSockets by default
# Ensure using wss:// in production
WS_URL = "wss://kle-exam.onrender.com/ws" if production else "ws://localhost:8000/ws"
```

---

## Summary Statistics

| Category | Issues Resolved |
|----------|----------------|
| Backend Server & Environment | 10 |
| Database & Migrations | 8 |
| Authentication & Authorization | 7 |
| API & Routing | 7 |
| Frontend Build & Dependencies | 8 |
| UI/UX & Responsive Design | 8 |
| PWA & Notifications | 7 |
| Deployment & Production | 6 |
| **Total** | **61** |

---

## Key Learnings

1. **Environment Setup**: Always use virtual environments and .env files
2. **Database**: Proper migration management and connection pooling critical
3. **Authentication**: JWT tokens preferred over sessions for API
4. **API Design**: Pydantic validation and proper error handling essential
5. **Frontend**: TypeScript and proper typing prevents many runtime errors
6. **Responsive**: Mobile-first design approach saves rework
7. **PWA**: HTTPS required, iOS needs special handling
8. **Deployment**: Environment variables and connection limits crucial

---

## Tools Used

- **Backend**: FastAPI, SQLAlchemy, Alembic, PostgreSQL, Redis
- **Frontend**: React, TypeScript, Vite, TailwindCSS, React Router
- **PWA**: vite-plugin-pwa, Workbox, Web Push
- **Deployment**: Render, GitHub Actions
- **Testing**: Pytest, Vitest, Playwright
- **Monitoring**: Custom logging, Error tracking

---

**Document Version**: 1.0  
**Author**: Development Team  
**Status**: Production-Ready ✅
