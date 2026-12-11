// Sidecar only: preserve the existing game adapter and share its serialized Python bridge.
#import <UIKit/UIKit.h>
#import <Foundation/Foundation.h>
#import <mach-o/dyld.h>
#import <mach-o/loader.h>
#import <CommonCrypto/CommonDigest.h>
#define PY_SSIZE_T_CLEAN
#include <Python/Python.h>
#include <mutex>
#include <cstring>
#include "UclHostContract.h"
static std::mutex* gHostMutex;
struct UclTLS { void* (*thunk)(UclTLS*); uintptr_t key; uintptr_t offset; };
static UclTLS* gHostTLS;
static uintptr_t gHostBase;
static UIViewController* gEfootxiRoot;
static bool uclHostReady() {
  if(gHostBase)return true;
  NSString* path=[NSBundle.mainBundle.bundlePath stringByAppendingPathComponent:@"Frameworks/ZiruOffline.dylib"];
  NSData* image=[NSData dataWithContentsOfFile:path];
  if(image.length<UCL_HOST_TEXT_OFFSET+UCL_HOST_TEXT_BYTES)return false;
  unsigned char digest[CC_SHA256_DIGEST_LENGTH];
  CC_SHA256((const char*)image.bytes+UCL_HOST_TEXT_OFFSET,(CC_LONG)UCL_HOST_TEXT_BYTES,digest);
  NSMutableString* hash=[NSMutableString string];for(int i=0;i<CC_SHA256_DIGEST_LENGTH;i++)[hash appendFormat:@"%02x",digest[i]];
  if(![hash isEqualToString:@UCL_HOST_TEXT_SHA256])return false;
  for(uint32_t i=0;i<_dyld_image_count();i++){
    const char* name=_dyld_get_image_name(i);if(!name || ![[[NSString stringWithUTF8String:name] stringByResolvingSymlinksInPath] isEqualToString:[path stringByResolvingSymlinksInPath]])continue;
    const mach_header_64* header=(const mach_header_64*)_dyld_get_image_header(i);
    if(header->magic!=MH_MAGIC_64 || header->filetype!=MH_DYLIB)return false;
    uintptr_t base=(uintptr_t)header;
    bool dataFits=false;const uint8_t* command=(const uint8_t*)(header+1);
    for(uint32_t j=0;j<header->ncmds;j++){
      const load_command* lc=(const load_command*)command;if(lc->cmdsize<sizeof(load_command))return false;
      if(lc->cmd==LC_SEGMENT_64){const segment_command_64* seg=(const segment_command_64*)lc;
        if(!strcmp(seg->segname,"__DATA"))dataFits=(seg->initprot&2) && UCL_HOST_MUTEX_RVA>=seg->vmaddr && UCL_HOST_MUTEX_RVA+sizeof(std::mutex)<=seg->vmaddr+seg->vmsize && UCL_HOST_TLS_RVA>=seg->vmaddr && UCL_HOST_TLS_RVA+sizeof(UclTLS)<=seg->vmaddr+seg->vmsize && UCL_HOST_ROOT_RVA>=seg->vmaddr && UCL_HOST_ROOT_RVA+sizeof(id)<=seg->vmaddr+seg->vmsize;
      }
      command+=lc->cmdsize;
    }
    if(!dataFits)return false;gHostMutex=(std::mutex*)(base+UCL_HOST_MUTEX_RVA);gHostTLS=(UclTLS*)(base+UCL_HOST_TLS_RVA);gHostBase=base;return true;
  }
  return false;
}
static NSString* efootxiPanelCall(NSString* cmd,NSString* req) {
  if(!uclHostReady())return @"{\"ok\":false,\"error\":\"Bản game không khớp cầu nối UCL\"}";
  std::lock_guard<std::mutex> lock(*gHostMutex);
  if(!gHostTLS->thunk)return @"{\"ok\":false,\"error\":\"Cầu nối I/O chưa sẵn sàng\"}";
  bool* backend=(bool*)gHostTLS->thunk(gHostTLS);
  if(!backend)return @"{\"ok\":false,\"error\":\"Cầu nối I/O chưa sẵn sàng\"}";
  struct Scope {bool* value;bool previous;explicit Scope(bool* p):value(p),previous(*p){*p=true;}~Scope(){*value=previous;}} io(backend);
  if(!Py_IsInitialized())return @"{\"ok\":false,\"error\":\"Máy chủ offline chưa chạy\"}";
  PyGILState_STATE gil=PyGILState_Ensure();
  PyObject* module=PyImport_ImportModule("efootxi_panel_ios");
  PyObject* result=module ? PyObject_CallMethod(module,"dispatch","ss",cmd.UTF8String,req.UTF8String ?: "{}") : nullptr;
  NSString* out=nil;
  if(result && PyUnicode_Check(result)){const char* text=PyUnicode_AsUTF8(result);if(text)out=[NSString stringWithUTF8String:text];}
  if(!out){PyErr_Print();out=@"{\"ok\":false,\"error\":\"Không thể xử lý thao tác UCL\"}";}
  Py_XDECREF(result);Py_XDECREF(module);PyGILState_Release(gil);return out;
}
#include "EfootxiUcl.inc"
extern "C" __attribute__((visibility("default"))) int efootxi_ucl_present_v1() {
  if(!uclHostReady())return 0;
  dispatch_async(dispatch_get_main_queue(),^{
    void* pointer=nullptr;std::memcpy(&pointer,(const void*)(gHostBase+UCL_HOST_ROOT_RVA),sizeof(pointer));
    id root=(__bridge id)pointer;
    if([root isKindOfClass:UIViewController.class]){gEfootxiRoot=root;efootxiPresentUcl();}
  });
  return 1;
}
