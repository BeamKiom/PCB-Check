"""กันเว็บล่มตอนเปิดให้คนนอกใช้: จำกัดจำนวนครั้งต่อคน และจำกัดความยาวคิว"""
import ipaddress
import math
import threading
import time
from collections import deque

WINDOW = 60  # วินาที


def visitor(host):
    """IPv6 นับทั้งวง /64 เพราะเครื่องเดียวเปลี่ยนเลขท้ายได้เรื่อย ๆ"""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    if ip.version == 4:
        return str(ip)
    if ip.ipv4_mapped:
        return str(ip.ipv4_mapped)
    return str(ipaddress.ip_network((int(ip), 64), strict=False))


class Rate:
    """คนหนึ่งใช้ได้ most ครั้งต่อนาที จำไว้ใน RAM ไม่เกิน 1-2 นาที"""

    def __init__(self, most, clock=time.monotonic):
        self.most, self.clock, self.hits, self.lock = most, clock, {}, threading.Lock()

    def wait(self, who):
        """0 = ใช้ได้ (นับแล้ว), มากกว่า 0 = ต้องรออีกกี่วินาที"""
        now = self.clock()
        with self.lock:
            times = self.hits.setdefault(who, deque())
            while times and now - times[0] >= WINDOW:
                times.popleft()
            if len(times) >= self.most:
                return max(1, math.ceil(WINDOW - (now - times[0])))
            times.append(now)
            return 0

    def forget_old(self):
        now = self.clock()
        with self.lock:
            for who in [w for w, t in self.hits.items() if not t or now - t[-1] >= WINDOW]:
                del self.hits[who]


class Gate:
    """ครอบ lock/semaphore ให้คนรอคิวได้ไม่เกิน waiting คน เกินนั้นปฏิเสธทันที ไม่กิน thread ของเว็บจนหมด"""

    def __init__(self, slots, waiting):
        self.slots, self.waiting, self.queued, self.lock = slots, waiting, 0, threading.Lock()

    def acquire(self, timeout):
        if self.slots.acquire(blocking=False):
            return True
        with self.lock:
            if self.queued >= self.waiting:
                return False
            self.queued += 1
        try:
            return self.slots.acquire(timeout=timeout)
        finally:
            with self.lock:
                self.queued -= 1

    def release(self):
        self.slots.release()
