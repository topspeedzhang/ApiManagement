// biometric.rs — macOS Touch ID (LocalAuthentication) + Keychain helpers.
//
// Only compiled on macOS via `#[cfg(target_os = "macos")]` in lib.rs.
//
// Dependencies (all already resolved in Cargo.lock — offline build works):
//   objc2           v0.6 — ObjC runtime, msg_send!, class!
//   block2          v0.6 — ObjC reply blocks via RcBlock
//   core-foundation v0.10 — safe CFString/CFData wrappers
//   core-foundation-sys v0.8 — raw CFDictionary / kCFType callbacks
//
// Security.framework and LocalAuthentication.framework are linked directly.

#![allow(non_upper_case_globals, clippy::missing_safety_doc)]

use std::{ffi::CString, os::raw::c_void, ptr};
use std::sync::{Arc, Condvar, Mutex};

use core_foundation::base::{TCFType, kCFAllocatorDefault};
use core_foundation::data::CFData;
use core_foundation::string::CFString;
use core_foundation_sys::{
    base::{CFRelease, CFTypeRef},
    data::{CFDataGetBytePtr, CFDataGetLength, CFDataRef},
    dictionary::{
        CFDictionaryCreate, CFDictionaryRef,
        kCFTypeDictionaryKeyCallBacks, kCFTypeDictionaryValueCallBacks,
    },
    number::kCFBooleanTrue,
};
use objc2::{class, msg_send, runtime::{AnyObject, Bool}};
use block2::RcBlock;

// ---------------------------------------------------------------------------
// Security.framework FFI
// ---------------------------------------------------------------------------

type OSStatus = i32;
const ERR_SEC_SUCCESS: OSStatus = 0;
const ERR_SEC_ITEM_NOT_FOUND: OSStatus = -25300;

// kSec* constants are CFStringRef values exported from Security.framework.
// We declare them as *const c_void to avoid importing a CFString type.
#[link(name = "Security", kind = "framework")]
extern "C" {
    static kSecClass: *const c_void;
    static kSecClassGenericPassword: *const c_void;
    static kSecAttrService: *const c_void;
    static kSecAttrAccount: *const c_void;
    static kSecValueData: *const c_void;
    static kSecReturnData: *const c_void;

    fn SecItemAdd(attrs: CFDictionaryRef, result: *mut CFTypeRef) -> OSStatus;
    fn SecItemCopyMatching(query: CFDictionaryRef, result: *mut CFTypeRef) -> OSStatus;
    fn SecItemDelete(query: CFDictionaryRef) -> OSStatus;
}

// LocalAuthentication framework (needed for ObjC messaging to LAContext).
#[link(name = "LocalAuthentication", kind = "framework")]
extern "C" {}

// ---------------------------------------------------------------------------
// Keychain helpers
// ---------------------------------------------------------------------------

const SERVICE: &str = "com.accountmgmt.vault";
const ACCOUNT: &str = "biometric_nonce";

pub fn keychain_store(secret: &str) -> Result<(), String> {
    // Delete any existing entry first to avoid errSecDuplicateItem.
    let _ = keychain_delete();

    unsafe {
        let svc = CFString::new(SERVICE);
        let acct = CFString::new(ACCOUNT);
        let data = CFData::from_buffer(secret.as_bytes());

        let keys: [*const c_void; 4] = [
            kSecClass,
            kSecAttrService,
            kSecAttrAccount,
            kSecValueData,
        ];
        let values: [*const c_void; 4] = [
            kSecClassGenericPassword,
            svc.as_concrete_TypeRef() as *const c_void,
            acct.as_concrete_TypeRef() as *const c_void,
            data.as_concrete_TypeRef() as *const c_void,
        ];

        let dict = CFDictionaryCreate(
            kCFAllocatorDefault,
            keys.as_ptr() as *const *const c_void,
            values.as_ptr() as *const *const c_void,
            4,
            &kCFTypeDictionaryKeyCallBacks,
            &kCFTypeDictionaryValueCallBacks,
        );

        let status = SecItemAdd(dict, ptr::null_mut());
        CFRelease(dict as CFTypeRef);

        if status == ERR_SEC_SUCCESS {
            Ok(())
        } else {
            Err(format!("SecItemAdd failed with OSStatus {status}"))
        }
    }
}

pub fn keychain_load() -> Result<Option<String>, String> {
    unsafe {
        let svc = CFString::new(SERVICE);
        let acct = CFString::new(ACCOUNT);
        let return_true = kCFBooleanTrue as *const _ as *const c_void;

        let keys: [*const c_void; 4] = [
            kSecClass,
            kSecAttrService,
            kSecAttrAccount,
            kSecReturnData,
        ];
        let values: [*const c_void; 4] = [
            kSecClassGenericPassword,
            svc.as_concrete_TypeRef() as *const c_void,
            acct.as_concrete_TypeRef() as *const c_void,
            return_true,
        ];

        let dict = CFDictionaryCreate(
            kCFAllocatorDefault,
            keys.as_ptr() as *const *const c_void,
            values.as_ptr() as *const *const c_void,
            4,
            &kCFTypeDictionaryKeyCallBacks,
            &kCFTypeDictionaryValueCallBacks,
        );

        let mut result: CFTypeRef = ptr::null_mut();
        let status = SecItemCopyMatching(dict, &mut result);
        CFRelease(dict as CFTypeRef);

        if status == ERR_SEC_ITEM_NOT_FOUND {
            return Ok(None);
        }
        if status != ERR_SEC_SUCCESS {
            return Err(format!("SecItemCopyMatching failed with OSStatus {status}"));
        }

        // result is a CFDataRef (create rule — we own it).
        let data_ref = result as CFDataRef;
        let len = CFDataGetLength(data_ref) as usize;
        let bytes_ptr = CFDataGetBytePtr(data_ref);
        let bytes = std::slice::from_raw_parts(bytes_ptr, len);
        let s = String::from_utf8(bytes.to_vec()).map_err(|e| e.to_string())?;
        CFRelease(result);
        Ok(Some(s))
    }
}

pub fn keychain_delete() -> Result<(), String> {
    unsafe {
        let svc = CFString::new(SERVICE);
        let acct = CFString::new(ACCOUNT);

        let keys: [*const c_void; 3] = [kSecClass, kSecAttrService, kSecAttrAccount];
        let values: [*const c_void; 3] = [
            kSecClassGenericPassword,
            svc.as_concrete_TypeRef() as *const c_void,
            acct.as_concrete_TypeRef() as *const c_void,
        ];

        let dict = CFDictionaryCreate(
            kCFAllocatorDefault,
            keys.as_ptr() as *const *const c_void,
            values.as_ptr() as *const *const c_void,
            3,
            &kCFTypeDictionaryKeyCallBacks,
            &kCFTypeDictionaryValueCallBacks,
        );

        let status = SecItemDelete(dict);
        CFRelease(dict as CFTypeRef);

        if status == ERR_SEC_SUCCESS || status == ERR_SEC_ITEM_NOT_FOUND {
            Ok(())
        } else {
            Err(format!("SecItemDelete failed with OSStatus {status}"))
        }
    }
}

// ---------------------------------------------------------------------------
// Biometric availability check
// ---------------------------------------------------------------------------

// LAPolicyDeviceOwnerAuthenticationWithBiometrics
const POLICY_BIOMETRICS: i64 = 1;

pub fn is_available() -> bool {
    unsafe {
        // [LAContext new] — alloc+init in one shot
        let ctx: *mut AnyObject = msg_send![class!(LAContext), new];
        if ctx.is_null() {
            return false;
        }
        let mut err: *mut AnyObject = ptr::null_mut();
        let ok: bool = msg_send![ctx, canEvaluatePolicy: POLICY_BIOMETRICS, error: &mut err];
        let _: () = msg_send![ctx, release];
        ok
    }
}

// ---------------------------------------------------------------------------
// Biometric authentication  (synchronous — blocks until the OS reply fires)
// ---------------------------------------------------------------------------

pub fn authenticate(reason: &str) -> Result<(), String> {
    // Shared slot: the ObjC reply block writes the result here.
    let pair: Arc<(Mutex<Option<Result<(), String>>>, Condvar)> =
        Arc::new((Mutex::new(None), Condvar::new()));
    let pair2 = pair.clone();

    // Build a heap-allocated (RC'd) reply block.
    // The closure captures `pair2: Arc<...>` which is Send + Sync + Clone.
    //
    // Argument types:
    //   - `Bool` = ObjC's `BOOL` (implements `Encode`; Rust `bool` does NOT)
    //   - `*mut AnyObject` = ObjC's `id` (implements `Encode` via `AnyObject: RefEncode`)
    let block: RcBlock<dyn Fn(Bool, *mut AnyObject)> = RcBlock::new(
        move |success: Bool, _error: *mut AnyObject| {
            let res = if success.as_bool() {
                Ok(())
            } else {
                Err("Touch ID authentication was not successful.".to_owned())
            };
            let (lock, cvar) = &*pair2;
            *lock.lock().unwrap() = Some(res);
            cvar.notify_one();
        },
    );

    unsafe {
        // Create LAContext and reason NSString.
        let ctx: *mut AnyObject = msg_send![class!(LAContext), new];
        if ctx.is_null() {
            return Err("Failed to create LAContext".to_owned());
        }

        let c = CString::new(reason).unwrap();
        let reason_ns: *mut AnyObject = msg_send![
            class!(NSString),
            stringWithUTF8String: c.as_ptr() as *const std::os::raw::c_char
        ];
        // Retain the reason string explicitly (the factory method returns
        // autoreleased; without an active run-loop autorelease pool on this
        // spawn_blocking thread the drain point is indeterminate).
        let _: () = msg_send![reason_ns, retain];

        // evaluatePolicy:localizedReason:reply:
        // The reply block is called on Apple's internal LA queue.
        let _: () = msg_send![
            ctx,
            evaluatePolicy: POLICY_BIOMETRICS,
            localizedReason: reason_ns,
            reply: &*block
        ];

        // Clean up ObjC objects (ctx retains block and reason_ns internally).
        let _: () = msg_send![reason_ns, release];
        let _: () = msg_send![ctx, release];
    }

    // Block until the reply block sets the result.
    let (lock, cvar) = &*pair;
    let mut guard = lock.lock().unwrap();
    while guard.is_none() {
        guard = cvar.wait(guard).unwrap();
    }
    guard.take().unwrap()
}
