// Native iOS match centre. All mutations run through the existing serialized Python bridge.
#ifdef EFOOTXI_IOS
@class EfootxiUclVC;
@interface EfootxiUclPicker : UITableViewController
@property(nonatomic,strong) NSArray* clubs;
@property(nonatomic,weak) EfootxiUclVC* owner;
@end
@interface EfootxiUclVC : UIViewController <UITableViewDataSource,UITableViewDelegate>
@property(nonatomic,strong) UITableView* table;
@property(nonatomic,strong) UISegmentedControl* tabs;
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
  [super viewDidLoad]; self.title=@"Champions League"; self.ownOnly=YES;
  self.view.backgroundColor=UIColor.systemGroupedBackgroundColor;
  self.navigationItem.leftBarButtonItem=[[UIBarButtonItem alloc] initWithTitle:@"Về game" style:UIBarButtonItemStylePlain target:self action:@selector(close)];
  self.tabs=[[UISegmentedControl alloc] initWithItems:@[@"Giải",@"BXH",@"Lịch",@"Nhánh đấu",@"Danh hiệu"]];
  self.tabs.selectedSegmentIndex=0; self.tabs.accessibilityLabel=@"Màn hình giải đấu";
  [self.tabs addTarget:self action:@selector(refresh) forControlEvents:UIControlEventValueChanged];
  self.tabs.translatesAutoresizingMaskIntoConstraints=NO; [self.view addSubview:self.tabs];
  self.table=[[UITableView alloc] initWithFrame:CGRectZero style:UITableViewStyleInsetGrouped];
  self.table.dataSource=self; self.table.delegate=self; self.table.rowHeight=UITableViewAutomaticDimension;
  self.table.estimatedRowHeight=76; self.table.translatesAutoresizingMaskIntoConstraints=NO;
  [self.view addSubview:self.table];
  self.spinner=[[UIActivityIndicatorView alloc] initWithActivityIndicatorStyle:UIActivityIndicatorViewStyleMedium];
  self.spinner.hidesWhenStopped=YES; self.spinner.translatesAutoresizingMaskIntoConstraints=NO;
  [self.view addSubview:self.spinner];
  UILayoutGuide* safe=self.view.safeAreaLayoutGuide;
  [NSLayoutConstraint activateConstraints:@[
    [self.tabs.topAnchor constraintEqualToAnchor:safe.topAnchor constant:8],
    [self.tabs.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor constant:16],
    [self.tabs.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor constant:-16],
    [self.tabs.heightAnchor constraintGreaterThanOrEqualToConstant:44],
    [self.table.topAnchor constraintEqualToAnchor:self.tabs.bottomAnchor constant:8],
    [self.table.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor],
    [self.table.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor],
    [self.table.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor],
    [self.spinner.centerXAnchor constraintEqualToAnchor:safe.centerXAnchor],
    [self.spinner.centerYAnchor constraintEqualToAnchor:safe.centerYAnchor]]];
  [self refresh];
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
      EfootxiUclVC* current=weak; if(!current || !current.view.window)return;
      current.working=NO;current.tabs.enabled=YES;[current.spinner stopAnimating];
      for(UIBarButtonItem* item in current.navigationItem.rightBarButtonItems)item.enabled=YES;
      if(![reply isKindOfClass:NSDictionary.class] || ![reply[@"ok"] boolValue]){
        NSString* reason=([reply isKindOfClass:NSDictionary.class] && [reply[@"error"] isKindOfClass:NSString.class]) ? reply[@"error"] : @"Không thể tải giải đấu. Hãy thử lại.";
        [current showError:reason];return;
      }
      if(done)done([reply[@"data"] isKindOfClass:NSDictionary.class] ? reply[@"data"] : @{});
    });
  });
}
- (void)refresh {
  [self request:@"ucl36_native_view" values:@{@"tab":@(self.tabs.selectedSegmentIndex),@"own_only":@(self.ownOnly)} done:^(NSDictionary* data){
    self.model=data; self.navigationItem.prompt=data[@"subtitle"];
    NSMutableArray* actions=[NSMutableArray arrayWithObject:[[UIBarButtonItem alloc] initWithBarButtonSystemItem:UIBarButtonSystemItemRefresh target:self action:@selector(refresh)]];
    if(self.tabs.selectedSegmentIndex==0){
      NSString* action=data[@"primary_action"];
      if([action isEqualToString:@"prepare"])[actions addObject:[[UIBarButtonItem alloc] initWithTitle:@"Chuẩn bị trận" style:UIBarButtonItemStyleDone target:self action:@selector(prepare)]];
      [actions addObject:[[UIBarButtonItem alloc] initWithTitle:[data[@"instance"] isKindOfClass:NSString.class] ? @"Giải mới" : @"Chọn CLB" style:UIBarButtonItemStylePlain target:self action:@selector(pickClub)]];
    } else if(self.tabs.selectedSegmentIndex==2){
      [actions addObject:[[UIBarButtonItem alloc] initWithTitle:self.ownOnly ? @"Tất cả trận" : @"Đội tôi" style:UIBarButtonItemStylePlain target:self action:@selector(toggleOwn)]];
    }
    self.navigationItem.rightBarButtonItems=actions;[self.table reloadData];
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
  picker.title=@"CLB đại diện";picker.clubs=self.model[@"clubs"];picker.owner=self;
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
- (NSInteger)numberOfSectionsInTableView:(UITableView*)tableView {return [self.model[@"sections"] count];}
- (NSInteger)tableView:(UITableView*)tableView numberOfRowsInSection:(NSInteger)section {return [self.model[@"sections"][section][@"rows"] count];}
- (NSString*)tableView:(UITableView*)tableView titleForHeaderInSection:(NSInteger)section {return self.model[@"sections"][section][@"title"];}
- (UITableViewCell*)tableView:(UITableView*)tableView cellForRowAtIndexPath:(NSIndexPath*)indexPath {
  UITableViewCell* cell=[tableView dequeueReusableCellWithIdentifier:@"ucl-row"];
  if(!cell)cell=[[UITableViewCell alloc] initWithStyle:UITableViewCellStyleSubtitle reuseIdentifier:@"ucl-row"];
  NSDictionary* row=self.model[@"sections"][indexPath.section][@"rows"][indexPath.row];
  cell.textLabel.text=row[@"title"];cell.detailTextLabel.text=row[@"detail"];
  cell.textLabel.font=[UIFont preferredFontForTextStyle:UIFontTextStyleBody];cell.detailTextLabel.font=[UIFont preferredFontForTextStyle:UIFontTextStyleFootnote];
  cell.textLabel.adjustsFontForContentSizeCategory=YES;cell.detailTextLabel.adjustsFontForContentSizeCategory=YES;
  cell.textLabel.numberOfLines=0;cell.detailTextLabel.numberOfLines=0;cell.textLabel.textColor=UIColor.labelColor;cell.detailTextLabel.textColor=UIColor.secondaryLabelColor;
  cell.backgroundColor=[row[@"own"] boolValue] ? [UIColor.systemBlueColor colorWithAlphaComponent:.12] : UIColor.secondarySystemGroupedBackgroundColor;
  cell.imageView.image=[row[@"trophy"] boolValue] ? [UIImage systemImageNamed:@"trophy.fill"] : nil;
  cell.imageView.tintColor=UIColor.systemOrangeColor;
  BOOL claim=[row[@"claim"] isKindOfClass:NSString.class] && [row[@"claim"] length]>0;
  cell.accessoryType=claim ? UITableViewCellAccessoryDisclosureIndicator : UITableViewCellAccessoryNone;
  cell.selectionStyle=claim ? UITableViewCellSelectionStyleDefault : UITableViewCellSelectionStyleNone;
  cell.accessibilityLabel=[NSString stringWithFormat:@"%@. %@",row[@"title"],row[@"detail"]];
  return cell;
}
- (void)tableView:(UITableView*)tableView didSelectRowAtIndexPath:(NSIndexPath*)indexPath {
  [tableView deselectRowAtIndexPath:indexPath animated:YES];if(self.working)return;
  NSDictionary* row=self.model[@"sections"][indexPath.section][@"rows"][indexPath.row];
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
  NSDictionary* club=self.clubs[indexPath.row];cell.textLabel.text=club[@"name"];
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
