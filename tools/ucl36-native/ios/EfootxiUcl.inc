// Native iOS match centre. All mutations run through the existing serialized Python bridge.
#ifdef EFOOTXI_IOS
static UIColor* UclColor(unsigned rgb) {return [UIColor colorWithRed:((rgb>>16)&255)/255.0 green:((rgb>>8)&255)/255.0 blue:(rgb&255)/255.0 alpha:1];}
static UIImage* UclFlat(UIColor* color) {UIGraphicsImageRenderer* r=[[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(2,2)];return [r imageWithActions:^(UIGraphicsImageRendererContext* ctx){[color setFill];UIRectFill(CGRectMake(0,0,2,2));}];}
static UIFont* UclHead(CGFloat size) {return [UIFont fontWithName:@"AvenirNextCondensed-DemiBold" size:size] ?: [UIFont boldSystemFontOfSize:size];}
static UILabel* UclText(NSString* text,CGFloat size,UIColor* color) {UILabel* l=[UILabel new];l.text=text;l.textColor=color;l.font=[UIFont systemFontOfSize:size weight:UIFontWeightMedium];l.numberOfLines=2;return l;}
#include "UclCrests.inc"
static UIImage* UclCrest(NSNumber* tid) {if(!tid)return nil;static NSCache* cache;static dispatch_once_t once;dispatch_once(&once,^{cache=[NSCache new];});UIImage* image=[cache objectForKey:tid];if(image)return image;NSString* encoded=UclCrestBytes()[tid];if(encoded){image=[UIImage imageWithData:[[NSData alloc] initWithBase64EncodedString:encoded options:0]];if(image)[cache setObject:image forKey:tid];}return image;}
static UIStackView* UclStack(NSArray<UIView*>* views,UILayoutConstraintAxis axis,CGFloat gap) {UIStackView* v=[[UIStackView alloc] initWithArrangedSubviews:views];v.axis=axis;v.spacing=gap;return v;}
static void UclPin(UIView* child,UIView* parent,CGFloat inset) {child.translatesAutoresizingMaskIntoConstraints=NO;[parent addSubview:child];[NSLayoutConstraint activateConstraints:@[[child.leadingAnchor constraintEqualToAnchor:parent.leadingAnchor constant:inset],[child.trailingAnchor constraintEqualToAnchor:parent.trailingAnchor constant:-inset],[child.topAnchor constraintEqualToAnchor:parent.topAnchor constant:inset],[child.bottomAnchor constraintEqualToAnchor:parent.bottomAnchor constant:-inset]]];}
static UIView* UclClub(NSNumber* tid,NSString* name,BOOL hero) {UIImageView* image=[[UIImageView alloc] initWithImage:UclCrest(tid)];image.contentMode=UIViewContentModeScaleAspectFit;[image.heightAnchor constraintEqualToConstant:(hero?62:32)].active=YES;UILabel* label=UclText(name ?: @"Chưa xác định",hero?18:13,UclColor(0xffffff));label.textAlignment=NSTextAlignmentCenter;UIStackView* box=UclStack(@[image,label],UILayoutConstraintAxisVertical,5);return box;}

@interface UclArena : UIView
@property(nonatomic,assign) BOOL gold;
@end
@implementation UclArena
- (void)drawRect:(CGRect)rect {
  CGContextRef c=UIGraphicsGetCurrentContext(); CGFloat w=self.bounds.size.width,h=self.bounds.size.height;
  UIColor* glow=UclColor(self.gold?0x69502a:0x1657be);
  NSArray* colors=@[(__bridge id)glow.CGColor,(__bridge id)UclColor(0x07193e).CGColor];
  CGColorSpaceRef rgb=CGColorSpaceCreateDeviceRGB();
  CGGradientRef g=CGGradientCreateWithColors(rgb,(__bridge CFArrayRef)colors,NULL);
  CGPoint p=CGPointMake(w*.5,h*.38);
  CGContextDrawRadialGradient(c,g,p,0,p,w*.54,kCGGradientDrawsAfterEndLocation);
  CGGradientRelease(g);CGColorSpaceRelease(rgb);
  for(int i=0;i<24;i++){
    UIBezierPath* arc=[UIBezierPath bezierPath];
    [arc moveToPoint:CGPointMake(0,h*(.14+i*.023))];
    [arc addQuadCurveToPoint:CGPointMake(w,h*(.86-i*.028)) controlPoint:CGPointMake(.54*w,h*(1.6-i*.074))];
    [[UclColor(self.gold?0xffdd8d:0x57cdff) colorWithAlphaComponent:i%6==0?.23:.075] setStroke];arc.lineWidth=.8;[arc stroke];
  }
  for(int i=1;i<=95;i++){
    CGFloat r=i%9==0?2:1;[[UIColor.whiteColor colorWithAlphaComponent:i%9==0?.72:.24] setFill];
    [[UIBezierPath bezierPathWithOvalInRect:CGRectMake(w*((i*173)%997)/997.,h*((i*i*37)%991)/991.,r,r)] fill];
  }
}
@end
static UIImage* UclCup() {
 UIGraphicsImageRenderer* renderer=[[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(148,140)];
 return [renderer imageWithActions:^(__unused UIGraphicsImageRendererContext* ctx){
   for(int i=0;i<2;i++){
     UIBezierPath* handle=[UIBezierPath bezierPath];[handle moveToPoint:CGPointMake(49,33)];
     [handle addCurveToPoint:CGPointMake(53,80) controlPoint1:CGPointMake(-10,-40) controlPoint2:CGPointMake(9,71)];
     if(i)[handle applyTransform:CGAffineTransformMake(-1,0,0,1,148,0)];
     [UclColor(0xf4c362) setStroke];handle.lineWidth=6;[handle stroke];
   }
   UIBezierPath* cup=[UIBezierPath bezierPath];[cup moveToPoint:CGPointMake(38,25)];
   [cup addCurveToPoint:CGPointMake(68,94) controlPoint1:CGPointMake(46,49) controlPoint2:CGPointMake(25,78)];
   [cup addLineToPoint:CGPointMake(65,110)];[cup addLineToPoint:CGPointMake(44,119)];[cup addLineToPoint:CGPointMake(104,119)];
   [cup addLineToPoint:CGPointMake(83,110)];[cup addLineToPoint:CGPointMake(80,94)];
   [cup addCurveToPoint:CGPointMake(110,25) controlPoint1:CGPointMake(123,78) controlPoint2:CGPointMake(102,49)];[cup closePath];
   CGContextRef c=UIGraphicsGetCurrentContext();CGContextSaveGState(c);[cup addClip];
   unsigned shades[]={0xa06420,0xffdc83,0xfff6ca,0xd79231,0xffda72,0x9c581a};
   for(int i=0;i<6;i++){[UclColor(shades[i]) setFill];UIRectFill(CGRectMake(32+i*14,20,15,100));}
   CGContextRestoreGState(c);[UclColor(0xffefae) setFill];UIRectFill(CGRectMake(36,23,76,5));UIRectFill(CGRectMake(42,122,64,7));
 }];
}
@class EfootxiUclVC;
@interface EfootxiUclPicker : UITableViewController
@property(nonatomic,strong) NSArray* clubs;
@property(nonatomic,weak) EfootxiUclVC* owner;
@end
@interface EfootxiUclVC : UIViewController <UITableViewDataSource,UITableViewDelegate>
@property(nonatomic,strong) UITableView* table;
@property(nonatomic,strong) UISegmentedControl* tabs;
@property(nonatomic,strong) UITableView* sideTable;
@property(nonatomic,strong) UIStackView* split;
@property(nonatomic,strong) NSLayoutConstraint* standingsWidth;
@property(nonatomic,strong) NSLayoutConstraint* roundsWidth;
@property(nonatomic,assign) NSInteger selectedRound;
- (NSArray*)sectionsForTable:(UITableView*)table;
- (void)layoutPanes;

@property(nonatomic,strong) UIActivityIndicatorView* spinner;
@property(nonatomic,strong) NSDictionary* model;
@property(nonatomic,assign) BOOL working;
@property(nonatomic,assign) BOOL ownOnly;
@property(nonatomic,copy) void (^onClose)(void);
- (void)chooseClub:(NSNumber*)team;
- (void)refresh;
- (void)showPicker;
@end
static __weak EfootxiUclVC* gEfootxiUclController;

@implementation EfootxiUclVC
- (UIInterfaceOrientationMask)supportedInterfaceOrientations { return UIInterfaceOrientationMaskLandscape; }
- (BOOL)prefersHomeIndicatorAutoHidden { return YES; }
- (void)viewDidLoad {
  [super viewDidLoad];self.title=@"CHAMPIONS LEAGUE";self.ownOnly=YES;self.selectedRound=0;
  self.view.backgroundColor=UclColor(0x05102a);self.overrideUserInterfaceStyle=UIUserInterfaceStyleDark;self.navigationController.overrideUserInterfaceStyle=UIUserInterfaceStyleDark;
  UINavigationBarAppearance* appearance=[UINavigationBarAppearance new];[appearance configureWithOpaqueBackground];appearance.backgroundColor=UclColor(0x05102a);appearance.shadowColor=UIColor.clearColor;appearance.titleTextAttributes=@{NSForegroundColorAttributeName:UIColor.whiteColor,NSFontAttributeName:UclHead(23)};
  self.navigationController.navigationBar.standardAppearance=appearance;self.navigationController.navigationBar.scrollEdgeAppearance=appearance;self.navigationController.navigationBar.compactAppearance=appearance;self.navigationController.navigationBar.tintColor=UIColor.whiteColor;
  self.navigationItem.leftBarButtonItem=[[UIBarButtonItem alloc] initWithTitle:@"‹ Về game" style:UIBarButtonItemStylePlain target:self action:@selector(close)];
  self.tabs=[[UISegmentedControl alloc] initWithItems:@[@"Tổng quan",@"Phân hạng",@"Lịch đấu",@"Loại trực tiếp",@"Danh hiệu"]];self.tabs.selectedSegmentIndex=0;self.tabs.accessibilityLabel=@"Màn hình giải đấu";
  [self.tabs setTitleTextAttributes:@{NSForegroundColorAttributeName:UclColor(0xb3c8ec),NSFontAttributeName:[UIFont boldSystemFontOfSize:14]} forState:UIControlStateNormal];
  [self.tabs setTitleTextAttributes:@{NSForegroundColorAttributeName:UIColor.whiteColor} forState:UIControlStateSelected];self.tabs.selectedSegmentTintColor=UclColor(0x1459be);self.tabs.backgroundColor=UclColor(0x0b1c40);self.tabs.layer.cornerRadius=0;
  [self.tabs setBackgroundImage:UclFlat(UclColor(0x0b1c40)) forState:UIControlStateNormal barMetrics:UIBarMetricsDefault];[self.tabs setBackgroundImage:UclFlat(UclColor(0x1459be)) forState:UIControlStateSelected barMetrics:UIBarMetricsDefault];[self.tabs setDividerImage:UclFlat(UclColor(0x0b1c40)) forLeftSegmentState:UIControlStateNormal rightSegmentState:UIControlStateNormal barMetrics:UIBarMetricsDefault];
  [self.tabs addTarget:self action:@selector(refresh) forControlEvents:UIControlEventValueChanged];self.tabs.translatesAutoresizingMaskIntoConstraints=NO;[self.view addSubview:self.tabs];
  self.table=[[UITableView alloc] initWithFrame:CGRectZero style:UITableViewStylePlain];self.sideTable=[[UITableView alloc] initWithFrame:CGRectZero style:UITableViewStylePlain];
  for(UITableView* table in @[self.table,self.sideTable]){table.dataSource=self;table.delegate=self;table.rowHeight=UITableViewAutomaticDimension;table.estimatedRowHeight=84;table.backgroundColor=UclColor(0x0b1c40);table.separatorColor=UclColor(0x203961);table.separatorInset=UIEdgeInsetsMake(0,12,0,12);table.sectionHeaderTopPadding=0;table.tableFooterView=[UIView new];}
  self.sideTable.hidden=YES;self.split=UclStack(@[self.table,self.sideTable],UILayoutConstraintAxisHorizontal,12);self.split.translatesAutoresizingMaskIntoConstraints=NO;[self.view addSubview:self.split];
  self.standingsWidth=[self.table.widthAnchor constraintEqualToAnchor:self.split.widthAnchor multiplier:.62];self.roundsWidth=[self.table.widthAnchor constraintEqualToConstant:156];
  self.spinner=[[UIActivityIndicatorView alloc] initWithActivityIndicatorStyle:UIActivityIndicatorViewStyleMedium];self.spinner.color=UIColor.whiteColor;self.spinner.hidesWhenStopped=YES;self.spinner.translatesAutoresizingMaskIntoConstraints=NO;[self.view addSubview:self.spinner];
  UILayoutGuide* safe=self.view.safeAreaLayoutGuide;
  UIView* accent=[UIView new];accent.backgroundColor=UclColor(0x52e6ff);accent.translatesAutoresizingMaskIntoConstraints=NO;[self.view addSubview:accent];
  [NSLayoutConstraint activateConstraints:@[[accent.topAnchor constraintEqualToAnchor:safe.topAnchor],[accent.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor],[accent.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor],[accent.heightAnchor constraintEqualToConstant:2],[self.tabs.topAnchor constraintEqualToAnchor:accent.bottomAnchor constant:6],[self.tabs.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor constant:12],[self.tabs.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor constant:-12],[self.tabs.heightAnchor constraintEqualToConstant:44],[self.split.topAnchor constraintEqualToAnchor:self.tabs.bottomAnchor constant:10],[self.split.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor constant:12],[self.split.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor constant:-12],[self.split.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor constant:-8],[self.spinner.centerXAnchor constraintEqualToAnchor:safe.centerXAnchor],[self.spinner.centerYAnchor constraintEqualToAnchor:safe.centerYAnchor]]];
  [self refresh];
}
- (void)layoutPanes {
  NSInteger tab=self.tabs.selectedSegmentIndex;self.standingsWidth.active=NO;self.roundsWidth.active=NO;self.sideTable.hidden=!(tab==1 || tab==3);
  self.standingsWidth.active=tab==1;self.roundsWidth.active=tab==3;
  if(self.selectedRound>=(NSInteger)[self.model[@"sections"] count])self.selectedRound=0;
  [self.table reloadData];[self.sideTable reloadData];
}
- (NSArray*)sectionsForTable:(UITableView*)table {
  if(self.tabs.selectedSegmentIndex==1 && table==self.sideTable)return self.model[@"side_sections"] ?: @[];
  if(self.tabs.selectedSegmentIndex==3 && table==self.sideTable){NSArray* all=self.model[@"sections"];return self.selectedRound<(NSInteger)all.count ? @[all[self.selectedRound]] : @[];}
  return self.model[@"sections"] ?: @[];
}
- (void)close { if(self.onClose)self.onClose(); }
- (void)showError:(NSString*)message {
  UIAlertController* alert=[UIAlertController alertControllerWithTitle:@"Chưa thực hiện được" message:message preferredStyle:UIAlertControllerStyleAlert];
  [alert addAction:[UIAlertAction actionWithTitle:@"Đóng" style:UIAlertActionStyleCancel handler:nil]];
  [alert addAction:[UIAlertAction actionWithTitle:@"Thử lại" style:UIAlertActionStyleDefault handler:^(__unused UIAlertAction* action){[self refresh];}]];
  [self presentViewController:alert animated:YES completion:nil];
}
- (void)request:(NSString*)cmd values:(NSDictionary*)values done:(void (^)(NSDictionary*))done {
  if(self.working)return; self.working=YES; self.tabs.enabled=NO; [self.spinner startAnimating];
  for(UIBarButtonItem* item in self.navigationItem.rightBarButtonItems)item.enabled=NO;
  NSData* encoded=[NSJSONSerialization dataWithJSONObject:values options:0 error:nil];
  if(!encoded){self.working=NO;self.tabs.enabled=YES;[self.spinner stopAnimating];[self showError:@"Dữ liệu thao tác không hợp lệ."];return;}
  NSString* input=[[NSString alloc] initWithData:encoded encoding:NSUTF8StringEncoding];
  __weak EfootxiUclVC* weak=self;
  dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0),^{
    NSString* raw=efootxiPanelCall(cmd,input);
    NSDictionary* reply=raw ? [NSJSONSerialization JSONObjectWithData:[raw dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil] : nil;
    dispatch_async(dispatch_get_main_queue(),^{
      EfootxiUclVC* current=weak; if(!current)return;
      current.working=NO;current.tabs.enabled=YES;[current.spinner stopAnimating];
      for(UIBarButtonItem* item in current.navigationItem.rightBarButtonItems)item.enabled=YES;
      if(![reply isKindOfClass:NSDictionary.class] || ![reply[@"ok"] boolValue]){
        NSString* reason=([reply isKindOfClass:NSDictionary.class] && [reply[@"error"] isKindOfClass:NSString.class]) ? reply[@"error"] : @"Không thể tải giải đấu. Hãy thử lại.";
        if(current.model)current.tabs.selectedSegmentIndex=[current.model[@"tab"] integerValue];[current showError:reason];return;
      }
      if(done)done([reply[@"data"] isKindOfClass:NSDictionary.class] ? reply[@"data"] : @{});
    });
  });
}
- (void)hideCup:(UIButton*)button {[button removeFromSuperview];}
- (void)showCup {
 if([self.view viewWithTag:852032] || self.working)return;
 NSDictionary* row=[[self.model[@"sections"] firstObject][@"rows"] firstObject];
 if(![row[@"trophy"] boolValue] || self.tabs.selectedSegmentIndex!=0)return;
 UIButton* cover=[UIButton buttonWithType:UIButtonTypeCustom];cover.tag=852032;
 cover.accessibilityLabel=[NSString stringWithFormat:@"%@. Chạm để tiếp tục",row[@"title"]];
 [cover addTarget:self action:@selector(hideCup:) forControlEvents:UIControlEventTouchUpInside];
 UclPin(cover,self.view,0);cover.clipsToBounds=YES;
 UclArena* bg=[UclArena new];bg.gold=YES;bg.userInteractionEnabled=NO;bg.contentMode=UIViewContentModeRedraw;UclPin(bg,cover,0);
 UIImageView* cup=[[UIImageView alloc] initWithImage:UclCup()];cup.contentMode=UIViewContentModeScaleAspectFit;
 
 UILabel* header=UclText(@"CHAMPIONS LEAGUE",13,UclColor(0xffdf8b));header.font=UclHead(18);
 UILabel* name=UclText(row[@"title"],30,UIColor.whiteColor);name.font=[UIFont boldSystemFontOfSize:30];name.numberOfLines=1;name.adjustsFontSizeToFitWidth=YES;
 UILabel* hint=UclText(@"Chạm để tiếp tục",13,UclColor(0xd3e5ff));
 UIStackView* box=UclStack(@[header,cup,name,hint],UILayoutConstraintAxisVertical,5);box.userInteractionEnabled=NO;
 for(UILabel* l in @[header,name,hint])l.textAlignment=NSTextAlignmentCenter;
 box.translatesAutoresizingMaskIntoConstraints=NO;[cover addSubview:box];[cup.heightAnchor constraintEqualToAnchor:cover.heightAnchor multiplier:.43].active=YES;
 [NSLayoutConstraint activateConstraints:@[[box.centerXAnchor constraintEqualToAnchor:cover.centerXAnchor],[box.centerYAnchor constraintEqualToAnchor:cover.centerYAnchor],[box.widthAnchor constraintEqualToAnchor:cover.widthAnchor multiplier:.8]]];
 [self.view layoutIfNeeded];
 if(UIAccessibilityIsReduceMotionEnabled())return;
 cup.transform=CGAffineTransformMakeTranslation(0,95);cup.alpha=0;name.alpha=0;
 [UIView animateWithDuration:1.18 delay:0 usingSpringWithDamping:.7 initialSpringVelocity:0 options:UIViewAnimationOptionAllowUserInteraction animations:^{cup.transform=CGAffineTransformIdentity;cup.alpha=1;} completion:nil];
 [UIView animateWithDuration:.5 delay:.55 options:UIViewAnimationOptionAllowUserInteraction animations:^{name.alpha=1;} completion:nil];
 for(int i=0;i<78;i++){
   CGFloat x=arc4random_uniform(1000)/1000.*cover.bounds.size.width;
   UIView* flake=[[UIView alloc] initWithFrame:CGRectMake(x,-12,4,9)];flake.backgroundColor=UclColor(i%3==0?0xffdb75:i%3==1?0x67eaff:0xffffff);flake.userInteractionEnabled=NO;[bg addSubview:flake];
   [UIView animateWithDuration:2.3+arc4random_uniform(180)/100. delay:.35+arc4random_uniform(190)/100. options:UIViewAnimationOptionCurveLinear|UIViewAnimationOptionAllowUserInteraction animations:^{flake.center=CGPointMake(x+(i%2?65:-65),cover.bounds.size.height+20);flake.transform=CGAffineTransformMakeRotation(i%2?3:-3);} completion:^(__unused BOOL ok){[flake removeFromSuperview];}];
 }
}
- (void)refresh {
  [self request:@"ucl36_native_view" values:@{@"tab":@(self.tabs.selectedSegmentIndex),@"own_only":@(self.ownOnly)} done:^(NSDictionary* data){
    self.model=data; self.navigationItem.prompt=nil;
    NSMutableArray* actions=[NSMutableArray arrayWithObject:[[UIBarButtonItem alloc] initWithBarButtonSystemItem:UIBarButtonSystemItemRefresh target:self action:@selector(refresh)]];
    if(self.tabs.selectedSegmentIndex==0){
      NSDictionary* first=[[data[@"sections"] firstObject][@"rows"] firstObject];
      if([first[@"trophy"] boolValue] && [data[@"instance"] isKindOfClass:NSString.class]){
        [actions addObject:[[UIBarButtonItem alloc] initWithTitle:@"Xem cúp" style:UIBarButtonItemStyleDone target:self action:@selector(showCup)]];
        NSUserDefaults* prefs=NSUserDefaults.standardUserDefaults;
        if(![[prefs stringForKey:@"efx.ucl.cup.seen"] isEqual:data[@"instance"]]){
          [self showCup];[prefs setObject:data[@"instance"] forKey:@"efx.ucl.cup.seen"];
        }
      }
      NSString* action=data[@"primary_action"];
      if([action isEqualToString:@"prepare"])[actions addObject:[[UIBarButtonItem alloc] initWithTitle:@"Chuẩn bị trận" style:UIBarButtonItemStyleDone target:self action:@selector(prepare)]];
      [actions addObject:[[UIBarButtonItem alloc] initWithTitle:[data[@"instance"] isKindOfClass:NSString.class] ? @"Giải mới" : @"Chọn CLB" style:UIBarButtonItemStylePlain target:self action:@selector(pickClub)]];
    } else if(self.tabs.selectedSegmentIndex==2){
      [actions addObject:[[UIBarButtonItem alloc] initWithTitle:self.ownOnly ? @"Tất cả trận" : @"Đội tôi" style:UIBarButtonItemStylePlain target:self action:@selector(toggleOwn)]];
    }
    self.navigationItem.rightBarButtonItems=actions;[self layoutPanes];
  }];
}
- (void)toggleOwn {self.ownOnly=!self.ownOnly;[self refresh];}
- (void)prepare {
  [self request:@"ucl36" values:@{@"action":@"prepare"} done:^(__unused NSDictionary* data){
    UIAlertController* alert=[UIAlertController alertControllerWithTitle:@"Đã chuẩn bị trận" message:@"Quay lại màn sự kiện UCL và bấm Bắt đầu để thi đấu." preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:@"Về game" style:UIAlertActionStyleDefault handler:^(__unused UIAlertAction* action){[self close];}]];
    [self presentViewController:alert animated:YES completion:nil];
  }];
}
- (void)showPicker {
  EfootxiUclPicker* picker=[[EfootxiUclPicker alloc] initWithStyle:UITableViewStyleInsetGrouped];
  picker.title=@"CLB đại diện";picker.overrideUserInterfaceStyle=UIUserInterfaceStyleDark;picker.clubs=self.model[@"clubs"];picker.owner=self;
  [self.navigationController pushViewController:picker animated:YES];
}
- (void)pickClub {
  if(!self.model)return;
  if(![self.model[@"instance"] isKindOfClass:NSString.class]){[self showPicker];return;}
  UIAlertController* alert=[UIAlertController alertControllerWithTitle:@"Tạo giải mới?" message:@"Giải đang chơi sẽ được thay thế. Đội hình, My League và các danh hiệu đã nhận được giữ lại." preferredStyle:UIAlertControllerStyleAlert];
  [alert addAction:[UIAlertAction actionWithTitle:@"Hủy" style:UIAlertActionStyleCancel handler:nil]];
  [alert addAction:[UIAlertAction actionWithTitle:@"Chọn CLB" style:UIAlertActionStyleDestructive handler:^(__unused UIAlertAction* action){[self showPicker];}]];
  [self presentViewController:alert animated:YES completion:nil];
}
- (void)chooseClub:(NSNumber*)team {
  [self request:@"ucl36" values:@{@"action":@"create",@"team_id":team,@"instance":self.model[@"instance"] ?: NSNull.null} done:^(__unused NSDictionary* data){[self refresh];}];
}
- (NSInteger)numberOfSectionsInTableView:(UITableView*)tableView {if(self.tabs.selectedSegmentIndex==3 && tableView==self.table)return 1;return [self sectionsForTable:tableView].count;}
- (NSInteger)tableView:(UITableView*)tableView numberOfRowsInSection:(NSInteger)section {if(self.tabs.selectedSegmentIndex==3 && tableView==self.table)return [self.model[@"sections"] count];return [[self sectionsForTable:tableView][section][@"rows"] count];}
- (CGFloat)tableView:(UITableView*)tableView heightForHeaderInSection:(NSInteger)section {return 35;}
- (UIView*)tableView:(UITableView*)tableView viewForHeaderInSection:(NSInteger)section {
  UIView* view=[UIView new];view.backgroundColor=UclColor(0x102958);
  if(self.tabs.selectedSegmentIndex==1 && tableView==self.table){
    NSMutableArray* fields=[NSMutableArray array];NSArray* titles=@[@"#",@"CLB",@"Tr",@"T",@"H",@"B",@"HS",@"Đ"];
    NSArray* widths=@[@26,@0,@30,@26,@26,@26,@34,@34];
    for(NSUInteger i=0;i<titles.count;i++){UILabel* l=UclText(titles[i],11,UclColor(0xb2d0ff));l.numberOfLines=1;if(i!=1){l.textAlignment=NSTextAlignmentCenter;[l.widthAnchor constraintEqualToConstant:[widths[i] doubleValue]].active=YES;}[fields addObject:l];}
    UclPin(UclStack(fields,UILayoutConstraintAxisHorizontal,2),view,8);return view;
  }
  NSString* title=(self.tabs.selectedSegmentIndex==3 && tableView==self.table) ? @"VÒNG ĐẤU" : [self sectionsForTable:tableView][section][@"title"];
  UILabel* label=UclText(title.uppercaseString,11,UclColor(0xb2d0ff));label.numberOfLines=1;UclPin(label,view,8);return view;
}
- (CGFloat)tableView:(UITableView*)tableView heightForRowAtIndexPath:(NSIndexPath*)indexPath {
  if(self.tabs.selectedSegmentIndex==3 && tableView==self.table)return 52;
  NSDictionary* row=[self sectionsForTable:tableView][indexPath.section][@"rows"][indexPath.row];NSString* kind=row[@"kind"];
  if([kind isEqualToString:@"standing"])return 32;
  if([kind isEqualToString:@"match"] || [kind isEqualToString:@"tie"])return tableView==self.sideTable ? 116 : self.tabs.selectedSegmentIndex==0 ? 162 : 120;
  return UITableViewAutomaticDimension;
}
- (UITableViewCell*)tableView:(UITableView*)tableView cellForRowAtIndexPath:(NSIndexPath*)indexPath {
  BOOL roundSelector=self.tabs.selectedSegmentIndex==3 && tableView==self.table;
  NSDictionary* row=roundSelector ? @{@"title":self.model[@"sections"][indexPath.row][@"title"],@"detail":@""} : [self sectionsForTable:tableView][indexPath.section][@"rows"][indexPath.row];
  NSString* kind=row[@"kind"] ?: @"text";
  UITableViewCell* cell=[[UITableViewCell alloc] initWithStyle:UITableViewCellStyleSubtitle reuseIdentifier:nil];
  cell.backgroundColor=[row[@"own"] boolValue] || (roundSelector && indexPath.row==self.selectedRound) ? UclColor(0x143d73) : UclColor(0x0b1c40);
  cell.textLabel.textColor=UIColor.whiteColor;cell.detailTextLabel.textColor=UclColor(0xb3c8ec);cell.textLabel.font=[UIFont systemFontOfSize:15 weight:UIFontWeightSemibold];cell.detailTextLabel.font=[UIFont systemFontOfSize:12];cell.textLabel.numberOfLines=0;cell.detailTextLabel.numberOfLines=0;
  if([kind isEqualToString:@"standing"]){
    int pos=[row[@"rank"] intValue];UIView* stripe=[UIView new];stripe.backgroundColor=UclColor(pos<=8?0x63f6cd:pos<=24?0x69abff:0x44557a);stripe.frame=CGRectMake(0,0,3,32);[cell.contentView addSubview:stripe];
    NSMutableArray* fields=[NSMutableArray array];UILabel* rank=UclText([row[@"rank"] description],13,UclColor([row[@"rank"] intValue]<=8 ? 0x63f6cd : 0xb3c8ec));rank.textAlignment=NSTextAlignmentCenter;[rank.widthAnchor constraintEqualToConstant:26].active=YES;[fields addObject:rank];
    UIImageView* crest=[[UIImageView alloc] initWithImage:UclCrest(row[@"team_id"])];crest.contentMode=UIViewContentModeScaleAspectFit;[crest.widthAnchor constraintEqualToConstant:22].active=YES;
    UILabel* team=UclText(row[@"team_name"],13,UIColor.whiteColor);team.numberOfLines=1;UIStackView* club=UclStack(@[crest,team],UILayoutConstraintAxisHorizontal,6);[fields addObject:club];
    NSArray* keys=@[@"played",@"won",@"drawn",@"lost",@"gd",@"points"];NSArray* widths=@[@30,@26,@26,@26,@34,@34];
    for(NSUInteger i=0;i<keys.count;i++){UILabel* number=UclText([row[keys[i]] description],13,UclColor(i==5 ? 0xffffff : 0xdae7ff));number.font=[UIFont monospacedDigitSystemFontOfSize:13 weight:i==5 ? UIFontWeightBold : UIFontWeightRegular];number.textAlignment=NSTextAlignmentCenter;[number.widthAnchor constraintEqualToConstant:[widths[i] doubleValue]].active=YES;[fields addObject:number];}
    UclPin(UclStack(fields,UILayoutConstraintAxisHorizontal,2),cell.contentView,8);
  }else if([kind isEqualToString:@"match"] || [kind isEqualToString:@"tie"]){
    BOOL hero=self.tabs.selectedSegmentIndex==0;
    if(hero || [row[@"own"] boolValue]){UclArena* arena=[UclArena new];arena.contentMode=UIViewContentModeRedraw;cell.backgroundView=arena;}
    UIView* home=UclClub(row[@"home_id"],row[@"home_name"],hero);UIView* away=UclClub(row[@"away_id"],row[@"away_name"],hero);UILabel* score=UclText(row[@"score"] ?: @"VS",30,UIColor.whiteColor);score.font=UclHead(hero ? 42 : 29);score.adjustsFontSizeToFitWidth=YES;score.textAlignment=NSTextAlignmentCenter;[score.widthAnchor constraintEqualToConstant:68].active=YES;
    UIStackView* match=UclStack(@[home,score,away],UILayoutConstraintAxisHorizontal,4);match.alignment=UIStackViewAlignmentCenter;[home.widthAnchor constraintEqualToAnchor:away.widthAnchor].active=YES;
    UILabel* detail=UclText(row[@"detail"],hero?14:11,UclColor(hero?0xaff5ff:0xdbeaff));detail.textAlignment=NSTextAlignmentCenter;
    UclPin(UclStack(@[detail,match],UILayoutConstraintAxisVertical,8),cell.contentView,12);
  }else{cell.textLabel.text=row[@"title"];cell.detailTextLabel.text=row[@"detail"];if([row[@"trophy"] boolValue]){cell.imageView.image=[UIImage systemImageNamed:@"trophy.fill"];cell.imageView.tintColor=UclColor(0xf2c14e);}}
  BOOL claim=[row[@"claim"] isKindOfClass:NSString.class] && [row[@"claim"] length]>0;
  cell.accessoryType=claim ? UITableViewCellAccessoryDisclosureIndicator : UITableViewCellAccessoryNone;cell.selectionStyle=claim || roundSelector ? UITableViewCellSelectionStyleDefault : UITableViewCellSelectionStyleNone;
  cell.accessibilityLabel=[NSString stringWithFormat:@"%@. %@",row[@"title"] ?: @"",row[@"detail"] ?: @""];return cell;
}
- (void)tableView:(UITableView*)tableView didSelectRowAtIndexPath:(NSIndexPath*)indexPath {
  [tableView deselectRowAtIndexPath:indexPath animated:YES];if(self.working)return;
  if(self.tabs.selectedSegmentIndex==3 && tableView==self.table){self.selectedRound=indexPath.row;[self.table reloadData];[self.sideTable reloadData];return;}
  NSDictionary* row=[self sectionsForTable:tableView][indexPath.section][@"rows"][indexPath.row];
  NSString* claim=row[@"claim"];if(![claim isKindOfClass:NSString.class] || !claim.length)return;
  [self request:@"ucl36_native_claim" values:@{@"instance":claim} done:^(NSDictionary* data){
    [self refresh];NSString* message=[data[@"mode"] isEqualToString:@"fixed"] ? @"Danh hiệu đã được ghi nhận. GP đang ở mức cố định của bản game." : [NSString stringWithFormat:@"Đã nhận %@ GP.",data[@"gp"] ?: @0];
    UIAlertController* alert=[UIAlertController alertControllerWithTitle:@"Phần thưởng vô địch" message:message preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:@"Đã hiểu" style:UIAlertActionStyleDefault handler:nil]];[self presentViewController:alert animated:YES completion:nil];
  }];
}
@end
@implementation EfootxiUclPicker
- (NSInteger)tableView:(UITableView*)tableView numberOfRowsInSection:(NSInteger)section {return self.clubs.count;}
- (UITableViewCell*)tableView:(UITableView*)tableView cellForRowAtIndexPath:(NSIndexPath*)indexPath {
  UITableViewCell* cell=[tableView dequeueReusableCellWithIdentifier:@"ucl-club"];
  if(!cell)cell=[[UITableViewCell alloc] initWithStyle:UITableViewCellStyleSubtitle reuseIdentifier:@"ucl-club"];
  NSDictionary* club=self.clubs[indexPath.row];cell.textLabel.text=club[@"name"];cell.imageView.image=UclCrest(club[@"id"]);cell.imageView.contentMode=UIViewContentModeScaleAspectFit;
  cell.detailTextLabel.text=[NSString stringWithFormat:@"Nhóm %@ · %@",club[@"pot"],club[@"association"]];
  cell.textLabel.font=[UIFont preferredFontForTextStyle:UIFontTextStyleBody];cell.textLabel.adjustsFontForContentSizeCategory=YES;cell.textLabel.numberOfLines=0;
  cell.detailTextLabel.font=[UIFont preferredFontForTextStyle:UIFontTextStyleFootnote];cell.detailTextLabel.adjustsFontForContentSizeCategory=YES;
  return cell;
}
- (void)tableView:(UITableView*)tableView didSelectRowAtIndexPath:(NSIndexPath*)indexPath {
  NSNumber* team=self.clubs[indexPath.row][@"id"];EfootxiUclVC* owner=self.owner;
  [self.navigationController popViewControllerAnimated:YES];[owner chooseClub:team];
}
@end
static void efootxiPresentUcl() {
  if(!NSThread.isMainThread){dispatch_async(dispatch_get_main_queue(),^{efootxiPresentUcl();});return;}
  if(gEfootxiUclController){[gEfootxiUclController refresh];return;}
  if(!gEfootxiRoot || gEfootxiRoot.presentedViewController)return;
  UIWindow* previous=nil;
  for(UIWindow* window in gEfootxiRoot.view.window.windowScene.windows)if(window.isKeyWindow)previous=window;
  __weak UIWindow* game=previous;__weak UIViewController* root=gEfootxiRoot;
  EfootxiUclVC* vc=[EfootxiUclVC new];gEfootxiUclController=vc;
  UINavigationController* nav=[[UINavigationController alloc] initWithRootViewController:vc];nav.modalPresentationStyle=UIModalPresentationFullScreen;
  vc.onClose=^{[root dismissViewControllerAnimated:YES completion:^{gEfootxiUclController=nil;if(game)[game makeKeyWindow];}];};
  [gEfootxiRoot.view.window makeKeyWindow];[gEfootxiRoot presentViewController:nav animated:YES completion:nil];
}
#endif

