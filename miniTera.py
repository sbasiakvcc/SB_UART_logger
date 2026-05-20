import os
import re
import threading
import queue
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import serial
from serial.tools import list_ports


class SerialTerminalApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Python Serial Terminal")
        self.root.geometry("1400x760")

        self.serial_port = None
        self.reader_thread = None
        self.stop_event = threading.Event()
        self.rx_queue = queue.Queue()
        self.log_file = None

        self.quick_buttons = []
        self.regex_vars = []
        self.regex_entries = []
        self.regex_compiled = []
        self.buttons_config_path = os.path.join(os.path.dirname(__file__), "quick_buttons.txt")

        self.build_ui()
        self.refresh_ports()
        self.update_regex_filters()
        self.root.after(50, self.process_rx_queue)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def build_ui(self):
        top = ttk.Frame(self.root, padding=8)
        top.pack(side=tk.TOP, fill=tk.X)

        ttk.Label(top, text="Port").grid(row=0, column=0, sticky="w")
        self.port_var = tk.StringVar()
        self.port_combo = ttk.Combobox(top, textvariable=self.port_var, width=18, state="readonly")
        self.port_combo.grid(row=1, column=0, padx=4, pady=2)

        ttk.Button(top, text="Refresh", command=self.refresh_ports).grid(row=1, column=1, padx=4)

        ttk.Label(top, text="Baud").grid(row=0, column=2, sticky="w")
        self.baud_var = tk.StringVar(value="115200")
        ttk.Combobox(
            top,
            textvariable=self.baud_var,
            width=10,
            values=["9600", "19200", "38400", "57600", "115200", "230400", "460800", "921600"]
        ).grid(row=1, column=2, padx=4, pady=2)

        ttk.Label(top, text="Data bits").grid(row=0, column=3, sticky="w")
        self.bytesize_var = tk.StringVar(value="8")
        ttk.Combobox(top, textvariable=self.bytesize_var, width=8, values=["5", "6", "7", "8"], state="readonly").grid(row=1, column=3, padx=4)

        ttk.Label(top, text="Parity").grid(row=0, column=4, sticky="w")
        self.parity_var = tk.StringVar(value="N")
        ttk.Combobox(top, textvariable=self.parity_var, width=8, values=["N", "E", "O", "M", "S"], state="readonly").grid(row=1, column=4, padx=4)

        ttk.Label(top, text="Stop bits").grid(row=0, column=5, sticky="w")
        self.stopbits_var = tk.StringVar(value="1")
        ttk.Combobox(top, textvariable=self.stopbits_var, width=8, values=["1", "1.5", "2"], state="readonly").grid(row=1, column=5, padx=4)

        ttk.Label(top, text="Line end").grid(row=0, column=6, sticky="w")
        self.line_end_var = tk.StringVar(value="CRLF")
        ttk.Combobox(top, textvariable=self.line_end_var, width=10, values=["None", "LF", "CR", "CRLF"], state="readonly").grid(row=1, column=6, padx=4)

        self.timestamp_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="Timestamp RX", variable=self.timestamp_var).grid(row=1, column=7, padx=8)

        self.hex_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="HEX view", variable=self.hex_var).grid(row=1, column=8, padx=8)

        self.autoscroll_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="Autoscroll", variable=self.autoscroll_var).grid(row=1, column=9, padx=8)

        self.connect_btn = ttk.Button(top, text="Connect", command=self.connect)
        self.connect_btn.grid(row=1, column=10, padx=4)

        self.disconnect_btn = ttk.Button(top, text="Disconnect", command=self.disconnect, state=tk.DISABLED)
        self.disconnect_btn.grid(row=1, column=11, padx=4)

        self.clear_btn = ttk.Button(top, text="Clear RX", command=self.clear_rx)
        self.clear_btn.grid(row=1, column=12, padx=4)

        self.save_btn = ttk.Button(top, text="Start log", command=self.toggle_logging)
        self.save_btn.grid(row=1, column=13, padx=4)

        self.reload_buttons_btn = ttk.Button(top, text="Reload buttons", command=self.load_quick_buttons)
        self.reload_buttons_btn.grid(row=1, column=14, padx=4)

        self.status_var = tk.StringVar(value="Disconnected")
        ttk.Label(self.root, textvariable=self.status_var, anchor="w", padding=(10, 4)).pack(side=tk.BOTTOM, fill=tk.X)

        paned = ttk.Panedwindow(self.root, orient=tk.VERTICAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        rx_paned = ttk.Panedwindow(paned, orient=tk.HORIZONTAL)
        tx_frame = ttk.Labelframe(paned, text="TX")
        paned.add(rx_paned, weight=4)
        paned.add(tx_frame, weight=1)

        rx_frame = ttk.Labelframe(rx_paned, text="RX")
        regex_frame = ttk.Labelframe(rx_paned, text="regEx_RX")
        rx_paned.add(rx_frame, weight=3)
        rx_paned.add(regex_frame, weight=2)

        self.rx_text = tk.Text(rx_frame, wrap="none", font=("Consolas", 10))
        rx_scroll_y = ttk.Scrollbar(rx_frame, orient="vertical", command=self.rx_text.yview)
        rx_scroll_x = ttk.Scrollbar(rx_frame, orient="horizontal", command=self.rx_text.xview)
        self.rx_text.configure(yscrollcommand=rx_scroll_y.set, xscrollcommand=rx_scroll_x.set)

        self.rx_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        rx_scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        rx_scroll_x.pack(side=tk.BOTTOM, fill=tk.X)

        regex_top = ttk.Frame(regex_frame)
        regex_top.pack(fill=tk.X, padx=6, pady=6)

        ttk.Label(regex_top, text="Regex 1").grid(row=0, column=0, sticky="w")
        ttk.Label(regex_top, text="Regex 2").grid(row=1, column=0, sticky="w")
        ttk.Label(regex_top, text="Regex 3").grid(row=2, column=0, sticky="w")

        self.regex_vars = [tk.StringVar(), tk.StringVar(), tk.StringVar()]
        self.regex_entries = []

        for i in range(3):
            e = ttk.Entry(regex_top, textvariable=self.regex_vars[i], width=36)
            e.grid(row=i, column=1, padx=4, pady=2, sticky="ew")
            e.bind("<KeyRelease>", self.update_regex_filters)
            self.regex_entries.append(e)

        regex_top.columnconfigure(1, weight=1)

        self.regex_text = tk.Text(regex_frame, wrap="none", font=("Consolas", 10))
        regex_scroll_y = ttk.Scrollbar(regex_frame, orient="vertical", command=self.regex_text.yview)
        regex_scroll_x = ttk.Scrollbar(regex_frame, orient="horizontal", command=self.regex_text.xview)
        self.regex_text.configure(yscrollcommand=regex_scroll_y.set, xscrollcommand=regex_scroll_x.set)

        self.regex_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
        regex_scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        regex_scroll_x.pack(side=tk.BOTTOM, fill=tk.X)

        tx_top = ttk.Frame(tx_frame)
        tx_top.pack(fill=tk.X, padx=6, pady=6)

        ttk.Label(tx_top, text="Send as").pack(side=tk.LEFT)
        self.tx_mode_var = tk.StringVar(value="Text")
        ttk.Combobox(tx_top, textvariable=self.tx_mode_var, values=["Text", "Hex"], width=8, state="readonly").pack(side=tk.LEFT, padx=6)

        self.quick_buttons_frame = ttk.Frame(tx_top)
        self.quick_buttons_frame.pack(side=tk.LEFT, padx=8)

        ttk.Button(tx_top, text="Send", command=self.send_data).pack(side=tk.RIGHT, padx=4)
        ttk.Button(tx_top, text="Send file...", command=self.send_file).pack(side=tk.RIGHT, padx=4)

        self.tx_text = tk.Text(tx_frame, height=6, wrap="none", font=("Consolas", 10))
        self.tx_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
        self.tx_text.bind("<Return>", self.on_tx_enter)
        self.tx_text.bind("<KP_Enter>", self.on_tx_enter)

        self.load_quick_buttons()

    def refresh_ports(self):
        ports = [p.device for p in list_ports.comports()]
        self.port_combo["values"] = ports
        if ports and not self.port_var.get():
            self.port_var.set(ports[0])

    def get_bytesize(self):
        return {
            "5": serial.FIVEBITS,
            "6": serial.SIXBITS,
            "7": serial.SEVENBITS,
            "8": serial.EIGHTBITS,
        }[self.bytesize_var.get()]

    def get_parity(self):
        return {
            "N": serial.PARITY_NONE,
            "E": serial.PARITY_EVEN,
            "O": serial.PARITY_ODD,
            "M": serial.PARITY_MARK,
            "S": serial.PARITY_SPACE,
        }[self.parity_var.get()]

    def get_stopbits(self):
        return {
            "1": serial.STOPBITS_ONE,
            "1.5": serial.STOPBITS_ONE_POINT_FIVE,
            "2": serial.STOPBITS_TWO,
        }[self.stopbits_var.get()]

    def connect(self):
        if self.serial_port and self.serial_port.is_open:
            return

        port = self.port_var.get().strip()
        if not port:
            messagebox.showerror("Błąd", "Wybierz port COM.")
            return

        try:
            self.serial_port = serial.Serial(
                port=port,
                baudrate=int(self.baud_var.get()),
                bytesize=self.get_bytesize(),
                parity=self.get_parity(),
                stopbits=self.get_stopbits(),
                timeout=0.2,
            )
        except Exception as e:
            messagebox.showerror("Błąd połączenia", str(e))
            return

        self.stop_event.clear()
        self.reader_thread = threading.Thread(target=self.reader_loop, daemon=True)
        self.reader_thread.start()

        self.connect_btn.config(state=tk.DISABLED)
        self.disconnect_btn.config(state=tk.NORMAL)
        self.status_var.set(f"Connected: {port} @ {self.baud_var.get()}")
        self.append_rx(f"*** Connected to {port} @ {self.baud_var.get()} ***\n", system=True)

    def disconnect(self):
        self.stop_event.set()

        try:
            if self.serial_port and self.serial_port.is_open:
                self.serial_port.close()
        except Exception:
            pass

        self.connect_btn.config(state=tk.NORMAL)
        self.disconnect_btn.config(state=tk.DISABLED)
        self.status_var.set("Disconnected")
        self.append_rx("*** Disconnected ***\n", system=True)

    def reader_loop(self):
        buffer = b""

        while not self.stop_event.is_set():
            try:
                data = self.serial_port.read(4096)
                if not data:
                    continue

                buffer += data

                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    line = line.rstrip(b"\r")
                    self.rx_queue.put(line)

            except Exception as e:
                self.rx_queue.put(f"*** RX error: {e} ***".encode("utf-8", errors="replace"))
                break

    def process_rx_queue(self):
        while True:
            try:
                raw = self.rx_queue.get_nowait()
            except queue.Empty:
                break

            if isinstance(raw, bytes):
                if self.hex_var.get():
                    payload = " ".join(f"{b:02X}" for b in raw)
                else:
                    payload = raw.decode("utf-8", errors="replace")

                prefix = ""
                if self.timestamp_var.get():
                    prefix = "[" + datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + "] "

                line = prefix + payload + "\n"
                self.append_rx(line)

                if self.check_regex_match(payload):
                    self.append_regex_rx(line)
            else:
                line = str(raw) + "\n"
                self.append_rx(line)
                if self.check_regex_match(str(raw)):
                    self.append_regex_rx(line)

        self.root.after(50, self.process_rx_queue)

    def append_rx(self, text, system=False):
        self.rx_text.insert(tk.END, text)
        if self.autoscroll_var.get():
            self.rx_text.see(tk.END)

        if self.log_file:
            try:
                self.log_file.write(text)
                self.log_file.flush()
            except Exception:
                pass

    def append_regex_rx(self, text):
        self.regex_text.insert(tk.END, text)
        if self.autoscroll_var.get():
            self.regex_text.see(tk.END)

    def clear_rx(self):
        self.rx_text.delete("1.0", tk.END)
        self.regex_text.delete("1.0", tk.END)

    def build_line_ending(self):
        return {
            "None": b"",
            "LF": b"\n",
            "CR": b"\r",
            "CRLF": b"\r\n",
        }[self.line_end_var.get()]

    def send_data(self):
        if not self.serial_port or not self.serial_port.is_open:
            messagebox.showwarning("Brak połączenia", "Najpierw połącz z portem.")
            return

        text = self.tx_text.get("1.0", tk.END).rstrip("\n")
        if not text:
            return

        try:
            if self.tx_mode_var.get() == "Hex":
                clean = text.replace(" ", "").replace("\n", "").replace("\r", "")
                data = bytes.fromhex(clean)
            else:
                data = text.encode("utf-8") + self.build_line_ending()

            self.serial_port.write(data)

            if self.tx_mode_var.get() == "Hex":
                shown = " ".join(f"{b:02X}" for b in data)
            else:
                shown = text

            self.append_rx(f"[TX] {shown}\n", system=True)
            self.tx_text.delete("1.0", tk.END)

        except Exception as e:
            messagebox.showerror("Błąd wysyłania", str(e))

    def on_tx_enter(self, event):
        self.send_data()
        return "break"

    def send_file(self):
        if not self.serial_port or not self.serial_port.is_open:
            messagebox.showwarning("Brak połączenia", "Najpierw połącz z portem.")
            return

        path = filedialog.askopenfilename()
        if not path:
            return

        try:
            with open(path, "rb") as f:
                data = f.read()
            self.serial_port.write(data)
            self.append_rx(f"[TX-FILE] Sent {len(data)} bytes from {path}\n", system=True)
        except Exception as e:
            messagebox.showerror("Błąd wysyłania pliku", str(e))

    def toggle_logging(self):
        if self.log_file:
            try:
                self.log_file.close()
            except Exception:
                pass
            self.log_file = None
            self.save_btn.config(text="Start log")
            self.append_rx("*** Logging stopped ***\n", system=True)
            return

        path = filedialog.asksaveasfilename(
            defaultextension=".log",
            filetypes=[("Log files", "*.log"), ("Text files", "*.txt"), ("All files", "*.*")]
        )
        if not path:
            return

        try:
            self.log_file = open(path, "a", encoding="utf-8")
            self.save_btn.config(text="Stop log")
            self.append_rx(f"*** Logging to {path} ***\n", system=True)
        except Exception as e:
            messagebox.showerror("Błąd pliku logu", str(e))

    def load_quick_buttons(self):
        for btn in self.quick_buttons:
            btn.destroy()
        self.quick_buttons.clear()

        if not os.path.exists(self.buttons_config_path):
            with open(self.buttons_config_path, "w", encoding="utf-8") as f:
                f.write("# format: Caption=String do wysłania\n")
                f.write("PING=AT\\r\\n\n")
                f.write("STATUS=status\\r\\n\n")
                f.write("RESET=reset\\r\\n\n")

        try:
            with open(self.buttons_config_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except Exception as e:
            self.append_rx(f"*** Button config read error: {e} ***\n", system=True)
            return

        for line in lines:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue

            caption, payload = line.split("=", 1)
            caption = caption.strip()
            payload = payload.strip()

            btn = ttk.Button(
                self.quick_buttons_frame,
                text=caption,
                command=lambda p=payload: self.send_quick_string(p)
            )
            btn.pack(side=tk.LEFT, padx=2)
            self.quick_buttons.append(btn)

    def send_quick_string(self, payload):
        if not self.serial_port or not self.serial_port.is_open:
            messagebox.showwarning("Brak połączenia", "Najpierw połącz z portem.")
            return

        try:
            payload = payload.encode("utf-8").decode("unicode_escape")
            data = payload.encode("utf-8")
            self.serial_port.write(data)
            shown = payload.replace("\r", "\\r").replace("\n", "\\n")
            self.append_rx(f"[TX-BTN] {shown}\n", system=True)
        except Exception as e:
            messagebox.showerror("Błąd wysyłania", str(e))

    def update_regex_filters(self, event=None):
        compiled = []

        for var in self.regex_vars:
            pattern = var.get().strip()
            if not pattern:
                continue
            try:
                compiled.append(re.compile(pattern))
            except re.error:
                pass

        self.regex_compiled = compiled

    def check_regex_match(self, text):
        if not self.regex_compiled:
            return False

        for rx in self.regex_compiled:
            try:
                if rx.search(text):
                    return True
            except Exception:
                pass
        return False

    def on_close(self):
        self.disconnect()
        if self.log_file:
            try:
                self.log_file.close()
            except Exception:
                pass
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = SerialTerminalApp(root)
    root.mainloop()