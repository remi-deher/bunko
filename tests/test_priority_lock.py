import threading
import time
import unittest

from bunko.priority_lock import Priority, PriorityLock


class TestPriorityLock(unittest.TestCase):
    def test_interactive_request_passes_waiting_prefetch(self):
        lock = PriorityLock()
        lock.acquire()
        order = []

        def run(name, priority):
            with lock.hold(priority):
                order.append(name)

        low = threading.Thread(target=run, args=('préchargement', Priority(True)))
        high = threading.Thread(target=run, args=('clic', Priority()))
        low.start()
        self.waiting(lock, 1)
        high.start()
        self.waiting(lock, 2)
        lock.release()
        low.join(2)
        high.join(2)
        self.assertEqual(order, ['clic', 'préchargement'])

    def test_opening_queued_prefetch_promotes_its_shared_ticket(self):
        lock = PriorityLock()
        lock.acquire()
        order = []
        first, promoted = Priority(True), Priority(True)

        def run(name, priority):
            with lock.hold(priority):
                order.append(name)

        a = threading.Thread(target=run, args=('autre', first))
        b = threading.Thread(target=run, args=('ouvert', promoted))
        a.start()
        self.waiting(lock, 1)
        b.start()
        self.waiting(lock, 2)
        promoted.promote()
        lock.release()
        a.join(2)
        b.join(2)
        self.assertEqual(order, ['ouvert', 'autre'])

    def waiting(self, lock, count):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            with lock._condition:
                if len(lock._waiting) == count:
                    return
            time.sleep(0.005)
        self.fail('les demandes ne sont pas entrées dans la file')
