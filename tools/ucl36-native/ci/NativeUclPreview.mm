// Simulator-only renderer. It never loads game code or player saves.
#import <UIKit/UIKit.h>
#import <Foundation/Foundation.h>
static UIViewController* gEfootxiRoot;
static NSDictionary* gFixture;
static NSString* efootxiPanelCall(NSString* command,NSString* input) {
  NSDictionary* request=[NSJSONSerialization JSONObjectWithData:[input dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
  NSDictionary* data=nil;
  if([command isEqualToString:@"ucl36_native_view"])data=gFixture[[NSUserDefaults.standardUserDefaults boolForKey:@"UclPreviewEmpty"] ? @"empty" : ([request[@"tab"] description] ?: @"0")];
  if([request[@"tab"] integerValue]==0 && [NSUserDefaults.standardUserDefaults integerForKey:@"UclPreviewTab"]==5)data=@{@"instance":@"preview205",@"sections":@[@{@"title":@"Kết quả giải",@"rows":@[@{@"title":@"Barcelona vô địch",@"trophy":@YES}]}]};
  if([command isEqualToString:@"ucl36"])data=@{};
  if([command isEqualToString:@"ucl36_native_claim"])data=@{@"gp":@1000000,@"mode":@"credited"};
  NSDictionary* reply=data ? @{@"ok":@YES,@"data":data} : @{@"ok":@NO,@"error":@"Simulator fixture only"};
  return [[NSString alloc] initWithData:[NSJSONSerialization dataWithJSONObject:reply options:0 error:nil] encoding:NSUTF8StringEncoding];
}
#include "../ios/EfootxiUcl.inc"
@interface UclPreviewDelegate : UIResponder <UIApplicationDelegate>
@property(nonatomic,strong) UIWindow* window;
@end
@implementation UclPreviewDelegate
- (BOOL)application:(UIApplication*)application didFinishLaunchingWithOptions:(NSDictionary*)options {
  NSString* path=[NSBundle.mainBundle pathForResource:@"NativeUclPreview" ofType:@"json"];
  gFixture=[NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfFile:path] options:0 error:nil];
  self.window=[[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];gEfootxiRoot=[UIViewController new];self.window.rootViewController=gEfootxiRoot;[self.window makeKeyAndVisible];
  dispatch_async(dispatch_get_main_queue(),^{
    efootxiPresentUcl();
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,NSEC_PER_SEC),dispatch_get_main_queue(),^{
      if([NSUserDefaults.standardUserDefaults integerForKey:@"UclPreviewTab"]==5)return;gEfootxiUclController.tabs.selectedSegmentIndex=[NSUserDefaults.standardUserDefaults integerForKey:@"UclPreviewTab"];
      [gEfootxiUclController refresh];
      if([NSUserDefaults.standardUserDefaults boolForKey:@"UclPreviewPicker"])dispatch_after(dispatch_time(DISPATCH_TIME_NOW,NSEC_PER_SEC/2),dispatch_get_main_queue(),^{[gEfootxiUclController showPicker];});
    });
  });
  return YES;
}
@end
int main(int argc,char* argv[]) {@autoreleasepool{return UIApplicationMain(argc,argv,nil,NSStringFromClass(UclPreviewDelegate.class));}}
