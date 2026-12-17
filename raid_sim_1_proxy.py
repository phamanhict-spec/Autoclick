from selenium_driverless.sync import webdriver
from selenium_driverless.types.by import By
import time
import random
import re
import base64
import socket
import threading
from urllib.parse import urlsplit, unquote

try:
    import config
except ImportError:
    raise SystemExit("Chua co file config.py - hay copy config.example.py thanh config.py va dien thong tin.")


class LocalProxyForwarder:
    """Proxy trung gian chay tren may (127.0.0.1), tu dong gan user/pass roi chuyen tiep sang proxy that.

    Chrome khong nhan user/pass trong --proxy-server, con set_single_proxy() cua selenium_driverless
    can extension ma Chrome ban moi (137+) khong cho nap nua. Vi vay Chrome se ket noi toi proxy
    trung gian nay (khong can mat khau), proxy trung gian them header xac thuc va gui sang proxy that.
    """

    def __init__(self, proxy_url):
        p = urlsplit(proxy_url)
        self.upstream = (p.hostname, p.port or 80)
        creds = f"{unquote(p.username or '')}:{unquote(p.password or '')}"
        self.auth_header = b"Proxy-Authorization: Basic " + base64.b64encode(creds.encode()) + b"\r\n"
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(100)
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._accept_loop, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def _accept_loop(self):
        while True:
            client, _ = self.server.accept()
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    def _handle(self, client):
        upstream = None
        try:
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = client.recv(65536)
                if not chunk:
                    return
                data += chunk
            head, body = data.split(b"\r\n\r\n", 1)
            lines = [l for l in head.split(b"\r\n")
                     if not l.lower().startswith((b"proxy-authorization:", b"proxy-connection:", b"connection:"))]
            if not lines[0].upper().startswith(b"CONNECT"):
                # moi request http thuong dung 1 ket noi rieng de request nao cung co header xac thuc
                lines.append(b"Connection: close")
            request = b"\r\n".join(lines) + b"\r\n" + self.auth_header + b"\r\n" + body
            upstream = socket.create_connection(self.upstream, timeout=30)
            upstream.settimeout(None)
            upstream.sendall(request)
            t = threading.Thread(target=self._pipe, args=(upstream, client), daemon=True)
            t.start()
            self._pipe(client, upstream)
            t.join()
        except OSError:
            pass
        finally:
            for s in (client, upstream):
                if s:
                    try:
                        s.close()
                    except OSError:
                        pass

    @staticmethod
    def _pipe(src, dst):
        try:
            while True:
                chunk = src.recv(65536)
                if not chunk:
                    break
                dst.sendall(chunk)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass


class BotTravian:
    def __init__(self):
        self.base_url = config.SERVER_URL.rstrip('/')
        self.maxtime = config.MAX_CYCLE_SLEEP
        self.mintime = config.MIN_CYCLE_SLEEP
        self.passw = config.PASSWORD
        self.user = config.USERNAME
        self.sim_village = config.SIM_VILLAGE_NAME
        self.click_offset = min(max(config.CLICK_OFFSET, 0), 0.45)
        self.proxy = config.PROXY
        self.agent = config.USER_AGENT
        self.dangnhap = False

        option = webdriver.ChromeOptions()
        if self.proxy:
            if urlsplit(self.proxy).username:
                # proxy co user/pass -> di qua proxy trung gian (xem LocalProxyForwarder)
                self.forwarder = LocalProxyForwarder(self.proxy)
                option.add_argument(f"--proxy-server={self.forwarder.url}")
            else:
                option.add_argument(f"--proxy-server={self.proxy}")
        option.add_argument(f"--user-agent={self.agent}")
        self.driver = webdriver.Chrome(options=option)
        self.driver.normalize_window()

    def url(self, path=""):
        """Tao url day du tu SERVER_URL, vd: self.url('resources')."""
        return f"{self.base_url}/{path.lstrip('/')}"

    def human_click(self, element):
        """Click vao 1 diem ngau nhien quanh tam element thay vi dung tam.

        Tu tinh toa do click (khong dung element.click() cua selenium_driverless vi ham do goi
        np.cross voi vector 2 chieu - NumPy ban moi da bo, se bao loi ValueError).
        """
        o = self.click_offset
        rect = self.driver.execute_script(
            "arguments[0].scrollIntoView({block: 'center', inline: 'center'});"
            "const r = arguments[0].getBoundingClientRect();"
            "return [r.left, r.top, r.width, r.height];", element)
        time.sleep(random.uniform(0.2, 0.5))
        left, top, width, height = rect
        if width < 1 or height < 1:
            # element khong hien thi (kich thuoc 0) -> click bang JS
            self.driver.execute_script("arguments[0].click();", element)
            return
        x = left + width * random.uniform(0.5 - o, 0.5 + o)
        y = top + height * random.uniform(0.5 - o, 0.5 + o)
        self.driver.current_pointer.click(x, y)

    def human_write(self, element, text):
        """Click vao o nhap lieu (lech tam nhu human_click) roi go text."""
        self.human_click(element)
        time.sleep(random.uniform(0.2, 0.5))
        element.write(text, click_on=False)

    def cyclesleep(self):
        t = random.randint(self.mintime, self.maxtime)
        print(f" sleep {t} giay")
        time.sleep(t)

    @staticmethod
    def randomsleep(z=1):
        t = random.randint(1, 3)
        time.sleep(t * z)

    def login(self):
        self.driver.get(self.url(), wait_load=True)
        self.randomsleep()
        login = self.driver.find_element(By.XPATH, "//input[contains(@name,'name')]", timeout=10)
        self.human_write(login, f"{self.user}")
        time.sleep(2)
        password = self.driver.find_element(By.XPATH, """//input[@type='password']""", timeout=10)
        self.human_write(password, f"{self.passw}")
        time.sleep(2)
        try:
            logas = self.driver.find_element(By.XPATH, """(//div[contains(.,'Login')])[13]""", timeout=10)
            self.human_click(logas)
        except:
            pass
        self.randomsleep(4)
        self.dangnhap = True

    def farmlist(self):
        try:
            #find farmlist plus link
            link = self.driver.find_element(By.XPATH,
                                            """//span[@class='name'][contains(.,'Farmlist')]""",
                                            timeout=10)
            self.human_click(link)
            time.sleep(4)
        except:
            print('Khong tim duoc farmlist plus link')
            pass
        try:
            farmlist = self.driver.find_element(By.XPATH,
                                            """(//div[contains(.,'Start all farm lists')])[10]""",
                                            timeout=10)
            self.human_click(farmlist)
            time.sleep(11)
            print('Da click farmlist')
        except:
            print('Khong click duoc all farm')
            pass

    # Cac o mo tai nguyen tren trang /resources, vd:
    # <a href="/building?id=1&inslot=1" class="good level ... level0" data-aid="1">
    FIELD_XPATH = "//div[@id='resourceFieldContainer']//a[contains(@class,'resourceField')]"
    UPGRADE_BUTTON_XPATH = ("//button[contains(@class,'textButtonV1') and contains(@class,'green')"
                            " and contains(@class,'build')]")

    def current_village_name(self):
        try:
            return self.driver.execute_script(
                "const i = document.querySelector('#villageName input');"
                "return i ? i.value.trim() : '';")
        except Exception:
            return ''

    def open_sim_village(self):
        """Mo trang mo tai nguyen (/resources) cua lang SIM bang cach click vao ten lang.

        Tra ve True neu dang dung o trang mo tai nguyen cua dung lang SIM.
        """
        try:
            self.driver.get(self.url('resources'), wait_load=True)
            self.randomsleep(1)
            if self.current_village_name() != self.sim_village:
                village = self.driver.find_element(
                    By.XPATH,
                    "//div[contains(@class,'listEntry') and contains(@class,'village')]"
                    f"//span[contains(@class,'name') and normalize-space(.)='{self.sim_village}']",
                    timeout=10)
                self.human_click(village)
                self.randomsleep(1)
            if '/resources' not in self.driver.current_url:
                tab = self.driver.find_element(By.XPATH, "//a[contains(@class,'resourceView')]", timeout=10)
                self.human_click(tab)
                self.randomsleep(1)
        except Exception as e:
            print(f'Khong mo duoc lang {self.sim_village}: {e}')
        if self.current_village_name() != self.sim_village or '/resources' not in self.driver.current_url:
            print(f'Khong o dung trang mo tai nguyen cua lang {self.sim_village}, bo qua lan sim nay')
            return False
        return True

    def resource_fields(self):
        """Doc 18 o mo: tra ve list (level, slot, href) cua cac o dang nang cap duoc (class 'good')."""
        rows = self.driver.execute_script(
            "return Array.from(document.querySelectorAll('#resourceFieldContainer a.resourceField'))"
            ".map(a => [a.getAttribute('data-aid'), a.className, a.getAttribute('href')]);") or []
        fields = []
        for slot, cls, href in rows:
            classes = str(cls).split()
            if 'good' not in classes or not slot:
                continue
            levels = [int(m.group(1)) for c in classes for m in [re.fullmatch(r'level(\d+)', c)] if m]
            fields.append((levels[-1] if levels else 0, int(slot), href))
        return fields

    def sim(self):
        if not self.open_sim_village():
            return
        upgrade = sorted(self.resource_fields())[:2]
        done = 0
        for level, slot, href in upgrade:
            try:
                field = self.driver.find_element(By.XPATH, f"{self.FIELD_XPATH}[@data-aid='{slot}']", timeout=10)
                self.human_click(field)
                time.sleep(2)
                if f'inslot={slot}' not in self.driver.current_url and '/building' not in self.driver.current_url:
                    # click khong chuyen trang (bi lop khac che) -> vao thang link cua o
                    self.driver.get(self.url(href), wait_load=True)
                    time.sleep(2)
                butoonup = self.driver.find_element(By.XPATH, self.UPGRADE_BUTTON_XPATH, timeout=5)
                self.human_click(butoonup)
                time.sleep(2)
                done += 1
                print(f'Da nang cap o {slot} (level {level} -> {level + 1})')
            except Exception as e:
                print(f'Khong nang cap duoc o {slot}: {e}')
            time.sleep(2)
            if not self.open_sim_village():
                break
        print(f'Da sim lang ({done} o duoc nang cap)')

    def trangchu(self):
        if self.dangnhap:
            self.driver.refresh()
            self.driver.get(self.url('resources'), wait_load=True)
            self.randomsleep()
            return True
        else:
            return False

    def thoatra(self):
        self.driver.refresh()
        self.randomsleep()
        thoatra = self.driver.find_element(By.XPATH, """(//a[@href='/logout'])[2]""", timeout=10)
        self.human_click(thoatra)
        self.driver.get(self.url())

    def quit(self):
        self.driver.refresh()
        self.driver.quit()


if __name__ == "__main__":
    bot = BotTravian()
    while True:
        if bot.dangnhap == False:
            bot.login()
        bot.sim()
        #bot.farmlist()
        #time.sleep(2)
        #bot.traincap()
        bot.cyclesleep()
