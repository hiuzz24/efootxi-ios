import os
import sys
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass
import json
import zipfile
import socket
import webbrowser
import threading
import asyncio
from http.server import HTTPServer, SimpleHTTPRequestHandler

ASSETS_DIR = os.path.dirname(__file__)
REPO_RESPONSES = os.path.join(os.path.dirname(__file__), 'exported_responses')
EXPORT_ZIP_PATH = os.path.join(os.path.dirname(__file__), 'pes_editor_export.zip')

def get_lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = '127.0.0.1'
    finally:
        s.close()
    return ip

async def push_responses_to_iphone(files_dict):
    try:
        from pymobiledevice3.lockdown import create_using_usbmux
        from pymobiledevice3.services.house_arrest import HouseArrestService
        ld = await create_using_usbmux()
        afc = await HouseArrestService.create(lockdown=ld, bundle_id='jp.konami.pesactionmobile')
        
        for fn, content in files_dict.items():
            base_fn = os.path.basename(fn)
            data = content.encode('utf-8') if isinstance(content, str) else content
            remote_path = f'/Documents/{base_fn}'
            try:
                h = await afc.fopen(remote_path, 'w')
                await afc.fwrite(h, data)
                await afc.fclose(h)
                print(f"  [USB] Successfully pushed: {remote_path} ({len(data)} bytes)", flush=True)
            except Exception as e:
                print(f"  [USB Warning] Error writing {remote_path}: {e}", flush=True)
        await afc.close()
        return True
    except Exception as e:
        print(f"[USB] Could not connect to device: {e}", flush=True)
        return False

class EFootbaseHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ASSETS_DIR, **kwargs)

    def do_POST(self):
        if self.path == '/api/export':
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length)
            
            pushed = False
            try:
                files = json.loads(post_data.decode('utf-8'))
                print(f"\n[EXPORT] Received {len(files)} files to export from eFootbase Editor...")
                
                # 1. Save files to local responses repo
                os.makedirs(REPO_RESPONSES, exist_ok=True)
                for fn, content in files.items():
                    base_fn = os.path.basename(fn)
                    local_p = os.path.join(REPO_RESPONSES, base_fn)
                    if isinstance(content, str):
                        with open(local_p, 'w', encoding='utf-8') as fp:
                            fp.write(content)
                    else:
                        with open(local_p, 'wb') as fp:
                            fp.write(content)
                    print(f"  ✓ Saved {base_fn} -> {local_p}")

                # 2. Package into zip file for user
                with zipfile.ZipFile(EXPORT_ZIP_PATH, 'w', compression=zipfile.ZIP_DEFLATED) as z:
                    for fn, content in files.items():
                        base_fn = os.path.basename(fn)
                        z.writestr(base_fn, content)
                print(f"  ✓ Created {EXPORT_ZIP_PATH}")

                # 3. Attempt direct push to connected iPhone
                try:
                    pushed = asyncio.run(push_responses_to_iphone(files))
                except Exception as ex:
                    print(f"  [USB Push Warning] {ex}")

                response_body = json.dumps({'ok': True, 'pushed_to_device': pushed, 'zip_path': EXPORT_ZIP_PATH}).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(response_body)))
                self.end_headers()
                self.wfile.write(response_body)
                return
            except Exception as e:
                print(f"[EXPORT ERROR] {e}")
                err_resp = json.dumps({'ok': False, 'error': str(e)}).encode('utf-8')
                self.send_response(500)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(err_resp)))
                self.end_headers()
                self.wfile.write(err_resp)
                return

        super().do_POST()

def run_server(port=8080):
    lan_ip = get_lan_ip()
    server_address = ('0.0.0.0', port)
    httpd = HTTPServer(server_address, EFootbaseHandler)
    
    print("=" * 65)
    print("      eFootbase - Ziru Database Editor (iOS & PC Edition)")
    print("=" * 65)
    print(f"  [*] Server đang chạy tại:")
    print(f"      - Trên máy tính này : http://localhost:{port}")
    print(f"      - Trên iPhone (cùng Wi-Fi/cáp) : http://{lan_ip}:{port}")
    print("-" * 65)
    print("  [HƯỚNG DẪN DÙNG TRÊN IPHONE]")
    print(f"  1. Mở Safari trên iPhone, nhập: http://{lan_ip}:{port}")
    print("  2. Bấm nút Chia sẻ (biểu tượng mũi tên lên) ở thanh dưới Safari.")
    print("  3. Chọn 'Thêm vào MH chính' (Add to Home Screen).")
    print("  4. Lúc này màn hình iPhone sẽ có icon app eFootbase!")
    print("     Mở lên sẽ chạy toàn màn hình cực mượt y hệt app gốc iOS.")
    print("=" * 65)
    print("  [*] Nhấn Ctrl+C để dừng server khi không sử dụng.\n")
    
    # Auto open in browser on PC
    threading.Timer(1.0, lambda: webbrowser.open(f'http://localhost:{port}')).start()
    
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nĐang dừng server...")
        httpd.server_close()

if __name__ == '__main__':
    port = 8080
    if len(sys.argv) > 1:
        try: port = int(sys.argv[1])
        except: pass
    run_server(port)
