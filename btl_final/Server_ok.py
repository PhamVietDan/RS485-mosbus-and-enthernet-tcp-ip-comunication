import socket
import json
import threading
from datetime import datetime
import sys
import struct
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import time
try:
    import requests
    REQUESTS_AVAILABLE = True
except Exception:
    REQUESTS_AVAILABLE = False

# Optional plotting (matplotlib)
try:
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    import matplotlib
    matplotlib.use("TkAgg")
    MATPLOTLIB_AVAILABLE = True
except Exception:
    MATPLOTLIB_AVAILABLE = False

# Server config
HOST = '192.168.137.1'
PORT = 65432

# Web Frontend config
WEB_URL = 'http://127.0.0.1:5000/ingest'

# Register constants
REG_ADDR = 0x07D0
REG_BAUD = 0x07D1
UPDATE_CONFIG = "update_config"

class ServerGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Server Monitor")
        self.root.geometry("800x600")
        
        self.server_running = False
        self.server_thread = None
        self.server_socket = None
        self.start_time = time.time()
        self.max_points = 500
        
        self.sensor_cache = {
            1: {"data": None, "conn": None, "read_count": 2},
            2: {"data": None, "conn": None, "read_count": 2},
            3: {"data": None, "conn": None, "read_count": 9}
        }

        # Dùng để định kỳ ghi 1 dòng tổng hợp ngang các sensor vào log
        self._last_agg_log_ms = 0

        # Time-series history per sensor
        self.history = {
            1: {"t": [], "humidity": [], "temperature": []},
            2: {"t": [], "humidity": [], "temperature": []},
            3: {
                "t": [],
                "moisture": [], "temperature": [], "conductivity": [], "ph": [],
                "nitrogen": [], "phosphate": [], "potassium": [], "salinity": [], "tds": []
            }
        }

        self.setup_gui()
        
    def setup_gui(self):
        # Frame điều khiển server
        control_frame = ttk.LabelFrame(self.root, text="Điều khiển Server", padding=10)
        control_frame.pack(fill=tk.X, padx=5, pady=5)
        
        self.start_btn = ttk.Button(control_frame, text="Start Server", command=self.toggle_server)
        self.start_btn.pack(side=tk.LEFT, padx=5)
        
        self.status_label = ttk.Label(control_frame, text="Server: Stopped", foreground="red")
        self.status_label.pack(side=tk.LEFT, padx=20)
        
        # Frame ghi thanh ghi
        write_frame = ttk.LabelFrame(self.root, text="Ghi thanh ghi", padding=10)
        write_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Label(write_frame, text="Sensor ID:").grid(row=0, column=0, padx=5)
        self.sensor_id = ttk.Entry(write_frame, width=10)
        self.sensor_id.grid(row=0, column=1, padx=5)
        
        ttk.Label(write_frame, text="Reg Addr (hex):").grid(row=0, column=2, padx=5)
        self.reg_addr = ttk.Entry(write_frame, width=10)
        self.reg_addr.grid(row=0, column=3, padx=5)
        
        ttk.Label(write_frame, text="Value:").grid(row=0, column=4, padx=5)
        self.value = ttk.Entry(write_frame, width=10)
        self.value.grid(row=0, column=5, padx=5)
        
        ttk.Button(write_frame, text="Write", command=self.write_register).grid(row=0, column=6, padx=5)

        # Frame cập nhật cấu hình
        update_frame = ttk.LabelFrame(self.root, text="Cập nhật cấu hình cảm biến", padding=10)
        update_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Label(update_frame, text="Sensor ID:").grid(row=0, column=0, padx=5)
        self.update_sensor_id = ttk.Entry(update_frame, width=5)
        self.update_sensor_id.grid(row=0, column=1, padx=5)
        
        self.update_btn = ttk.Button(update_frame, text="Cập nhật cấu hình", 
                                   command=self.request_config_update)
        self.update_btn.grid(row=0, column=2, padx=5)
        
        self.update_status = ttk.Label(update_frame, text="", foreground="blue")
        self.update_status.grid(row=0, column=3, padx=15)
        
        # Frame hiển thị dữ liệu cảm biến
        sensors_frame = ttk.LabelFrame(self.root, text="Dữ liệu cảm biến", padding=10)
        sensors_frame.pack(fill=tk.X, padx=5, pady=5)
        
        self.sensor_labels = {}
        for i in [1, 2, 3]:
            frame = ttk.Frame(sensors_frame)
            frame.pack(fill=tk.X, pady=2)
            if i == 3:
                # Sensor 3 is soil sensor: 9 registers
                self.sensor_labels[i] = {
                    'status': ttk.Label(frame, text=f"Cảm biến {i}: Chưa kết nối", width=25),
                    'moist': ttk.Label(frame, text="Moist: ---%", width=18),
                    'temp': ttk.Label(frame, text="Temp: ---°C", width=15),
                    'cond': ttk.Label(frame, text="Cond: ---", width=15),
                    'ph': ttk.Label(frame, text="pH: ---", width=10),
                    'n': ttk.Label(frame, text="N: ---", width=10),
                    'p': ttk.Label(frame, text="P: ---", width=10),
                    'k': ttk.Label(frame, text="K: ---", width=10),
                    'sal': ttk.Label(frame, text="Sal: ---", width=10),
                    'tds': ttk.Label(frame, text="TDS: ---", width=12)
                }
                self.sensor_labels[i]['status'].pack(side=tk.LEFT, padx=3)
                self.sensor_labels[i]['moist'].pack(side=tk.LEFT, padx=3)
                self.sensor_labels[i]['temp'].pack(side=tk.LEFT, padx=3)
                self.sensor_labels[i]['cond'].pack(side=tk.LEFT, padx=3)
                self.sensor_labels[i]['ph'].pack(side=tk.LEFT, padx=3)
                self.sensor_labels[i]['n'].pack(side=tk.LEFT, padx=3)
                self.sensor_labels[i]['p'].pack(side=tk.LEFT, padx=3)
                self.sensor_labels[i]['k'].pack(side=tk.LEFT, padx=3)
                self.sensor_labels[i]['sal'].pack(side=tk.LEFT, padx=3)
                self.sensor_labels[i]['tds'].pack(side=tk.LEFT, padx=3)
            else:
                # Sensors 1-2: humidity sensors
                self.sensor_labels[i] = {
                    'status': ttk.Label(frame, text=f"Cảm biến {i}: Chưa kết nối", width=30),
                    'humid': ttk.Label(frame, text="Độ ẩm: ---%", width=20),
                    'temp': ttk.Label(frame, text="Nhiệt độ: ---°C", width=20)
                }
                self.sensor_labels[i]['status'].pack(side=tk.LEFT, padx=5)
                self.sensor_labels[i]['humid'].pack(side=tk.LEFT, padx=5)
                self.sensor_labels[i]['temp'].pack(side=tk.LEFT, padx=5)
        
        # TX/RX Frame Display
        txrx_frame = ttk.LabelFrame(self.root, text="TX/RX Modbus Frames", padding=10)
        txrx_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        self.txrx_notebook = ttk.Notebook(txrx_frame)
        self.txrx_notebook.pack(fill=tk.BOTH, expand=True)
        
        self.txrx_texts = {}
        for i in [1, 2, 3]:
            tab = ttk.Frame(self.txrx_notebook)
            self.txrx_notebook.add(tab, text=f"Sensor {i}")
            
            text_widget = scrolledtext.ScrolledText(tab, height=8, font=('Courier', 9), wrap='none')
            text_widget.pack(fill=tk.BOTH, expand=True)
            self.txrx_texts[i] = text_widget
        
        # Console log
        # Charts (matplotlib) - optional
        if MATPLOTLIB_AVAILABLE:
            charts_frame = ttk.LabelFrame(self.root, text="Biểu đồ theo thời gian", padding=10)
            charts_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

            self.charts_notebook = ttk.Notebook(charts_frame)
            self.charts_notebook.pack(fill=tk.BOTH, expand=True)

            # Tab for Sensor 1 & 2
            tab_s12 = ttk.Frame(self.charts_notebook)
            self.charts_notebook.add(tab_s12, text="Sensor 1 & 2")

            fig_s12 = Figure(figsize=(7.5, 3.0), dpi=100)
            self.ax_s1 = fig_s12.add_subplot(1, 2, 1)
            self.ax_s1_t = self.ax_s1.twinx()
            self.ax_s2 = fig_s12.add_subplot(1, 2, 2)
            self.ax_s2_t = self.ax_s2.twinx()

            self.line_s1_h, = self.ax_s1.plot([], [], 'b-', label='Humidity (%)')
            self.line_s1_t, = self.ax_s1_t.plot([], [], 'r-', label='Temp (°C)')
            self.ax_s1.set_title("Sensor 1")
            self.ax_s1.set_xlabel("Time (s)")
            self.ax_s1.set_ylabel("Humidity (%)")
            self.ax_s1_t.set_ylabel("Temp (°C)")
            self.ax_s1.grid(True, linestyle=':')

            self.line_s2_h, = self.ax_s2.plot([], [], 'b-', label='Humidity (%)')
            self.line_s2_t, = self.ax_s2_t.plot([], [], 'r-', label='Temp (°C)')
            self.ax_s2.set_title("Sensor 2")
            self.ax_s2.set_xlabel("Time (s)")
            self.ax_s2.set_ylabel("Humidity (%)")
            self.ax_s2_t.set_ylabel("Temp (°C)")
            self.ax_s2.grid(True, linestyle=':')

            self.ax_s1.legend(loc='upper left'); self.ax_s1_t.legend(loc='upper right')
            self.ax_s2.legend(loc='upper left'); self.ax_s2_t.legend(loc='upper right')

            self.canvas_s12 = FigureCanvasTkAgg(fig_s12, master=tab_s12)
            self.canvas_s12.get_tk_widget().pack(fill=tk.BOTH, expand=True)

            # Tab for Sensor 3
            tab_s3 = ttk.Frame(self.charts_notebook)
            self.charts_notebook.add(tab_s3, text="Sensor 3")

            fig_s3 = Figure(figsize=(7.5, 5.0), dpi=100)
            self.ax_s3 = []
            self.lines_s3 = {}
            metrics = [
                ('moisture', 'Moisture (%)'),
                ('temperature', 'Temperature (°C)'),
                ('conductivity', 'Conductivity (µS/cm)'),
                ('ph', 'pH'),
                ('nitrogen', 'Nitrogen (mg/kg)'),
                ('phosphate', 'Phosphate (mg/kg)'),
                ('potassium', 'Potassium (mg/kg)'),
                ('salinity', 'Salinity'),
                ('tds', 'TDS'),
            ]
            for idx, (key, title) in enumerate(metrics):
                ax = fig_s3.add_subplot(3, 3, idx + 1)
                line, = ax.plot([], [], '-', label=title)
                ax.set_title(title, fontsize=9)
                ax.set_xlabel("Time (s)", fontsize=8)
                ax.set_ylabel(title.split(' ', 1)[-1], fontsize=8)
                ax.grid(True, linestyle=':')
                self.ax_s3.append(ax)
                self.lines_s3[key] = (ax, line)

            fig_s3.tight_layout()
            self.canvas_s3 = FigureCanvasTkAgg(fig_s3, master=tab_s3)
            self.canvas_s3.get_tk_widget().pack(fill=tk.BOTH, expand=True)

            # periodic plot refresh
            self.root.after(2000, self.refresh_plots)
        else:
            ttk.Label(self.root, text="(Cài matplotlib: pip install matplotlib để xem biểu đồ)", foreground="gray").pack(fill=tk.X, padx=5)

        log_frame = ttk.LabelFrame(self.root, text="Console Log", padding=10)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.log_text = scrolledtext.ScrolledText(log_frame, height=10)
        self.log_text.pack(fill=tk.BOTH, expand=True)

    def request_config_update(self):
        try:
            sensor_id = int(self.update_sensor_id.get())
            
            if sensor_id in self.sensor_cache:
                conn = self.sensor_cache[sensor_id]["conn"]
                if conn:
                    command = {
                        "command": UPDATE_CONFIG,
                        "sensor_id": sensor_id,
                        "timestamp": datetime.now().isoformat()
                    }
                    conn.sendall(json.dumps(command).encode())
                    self.update_status.config(
                        text=f"Đã gửi yêu cầu cập nhật đến cảm biến {sensor_id}",
                        foreground="blue"
                    )
                    self.log(f"Đã gửi yêu cầu cập nhật cấu hình đến cảm biến {sensor_id}")
                else:
                    self.update_status.config(
                        text=f"Cảm biến {sensor_id} chưa kết nối",
                        foreground="red"
                    )
                    messagebox.showwarning("Warning", f"Cảm biến {sensor_id} chưa kết nối")
            else:
                self.update_status.config(
                    text="ID cảm biến không hợp lệ",
                    foreground="red"
                )
                messagebox.showwarning("Warning", "ID cảm biến không hợp lệ")
                
        except ValueError:
            self.update_status.config(
                text="ID cảm biến không hợp lệ",
                foreground="red"
            )
            messagebox.showerror("Error", "ID cảm biến không hợp lệ")
        except Exception as e:
            self.update_status.config(
                text=f"Lỗi: {str(e)}",
                foreground="red"
            )
            messagebox.showerror("Error", f"Lỗi gửi yêu cầu: {str(e)}")
        
    def log(self, message):
        self.log_text.insert(tk.END, f"{datetime.now().strftime('%H:%M:%S')} - {message}\n")
        self.log_text.see(tk.END)
        
    def toggle_server(self):
        if not self.server_running:
            self.start_server()
        else:
            self.stop_server()
            
    def start_server(self):
        try:
            self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server_socket.bind((HOST, PORT))
            self.server_socket.listen(5)
            
            self.server_running = True
            self.server_thread = threading.Thread(target=self.server_loop, daemon=True)
            self.server_thread.start()
            
            self.start_btn.config(text="Stop Server")
            self.status_label.config(text="Server: Running", foreground="green")
            self.log(f"Server started on {HOST}:{PORT}")
            
        except Exception as e:
            messagebox.showerror("Error", f"Cannot start server: {str(e)}")
            
    def stop_server(self):
        self.server_running = False
        if self.server_socket:
            self.server_socket.close()
        self.start_btn.config(text="Start Server")
        self.status_label.config(text="Server: Stopped", foreground="red")
        self.log("Server stopped")
        
    def server_loop(self):
        while self.server_running:
            try:
                conn, addr = self.server_socket.accept()
                client_thread = threading.Thread(
                    target=self.handle_client,
                    args=(conn, addr),
                    daemon=True
                )
                client_thread.start()
            except:
                if self.server_running:
                    self.log("Server error - restarting...")
                    
    def handle_client(self, conn, addr):
        self.log(f"New connection from {addr[0]}:{addr[1]}")
        client_sensor_id = None
        
        try:
            buffer = b""
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                    
                buffer += data
                try:
                    payload = json.loads(buffer.decode())
                    buffer = b""
                    
                    if "sensor_id" in payload:
                        client_sensor_id = payload["sensor_id"]
                        self.sensor_cache[client_sensor_id]["conn"] = conn
                        self.update_sensor_status(client_sensor_id, True)
                    
                    if "command_response" in payload:
                        if payload.get("command_response") == "Configuration update":
                            status = "thành công" if payload.get("status") == "OK" else "thất bại"
                            self.update_status.config(
                                text=f"Cập nhật {status}: {payload.get('message', '')}",
                                foreground="green" if status == "thành công" else "red"
                            )
                        self.log(f"Phản hồi từ client: {payload['command_response']}")
                        continue
                        
                    self.update_sensor_data(payload)
                    
                    # Gửi dữ liệu đến web frontend trong thread riêng
                    threading.Thread(target=self.send_to_web, args=(payload.copy(),), daemon=True).start()
                    
                    response = {
                        "status": "OK",
                        "received_at": datetime.now().isoformat()
                    }
                    conn.sendall(json.dumps(response).encode())
                    
                except json.JSONDecodeError:
                    continue
                except Exception as e:
                    self.log(f"Error processing data: {e}")
                    buffer = b""
                    
        except Exception as e:
            self.log(f"Connection error: {e}")
        finally:
            if client_sensor_id and client_sensor_id in self.sensor_cache:
                self.sensor_cache[client_sensor_id]["conn"] = None
                self.update_sensor_status(client_sensor_id, False)
            conn.close()
            self.log(f"Client {addr[0]}:{addr[1]} disconnected")
            
    def send_to_web(self, payload):
        """Gửi dữ liệu đến web frontend qua HTTP POST"""
        try:
            if not REQUESTS_AVAILABLE:
                # requests not installed; skip sending to web
                self.log("⚠ 'requests' library not installed; skipping web send")
                return
            response = requests.post(WEB_URL, json=payload, timeout=2)
            if response.status_code == 200:
                self.log(f"✓ Đã gửi dữ liệu sensor {payload.get('sensor_id')} đến web")
            else:
                self.log(f"⚠ Web trả về status {response.status_code}")
        except requests.exceptions.ConnectionError:
            # Không log nếu web chưa chạy để tránh spam
            pass
        except Exception as e:
            self.log(f"⚠ Lỗi gửi đến web: {e}")
    
    def update_sensor_status(self, sensor_id, connected):
        if sensor_id in self.sensor_labels:
            status = "Đã kết nối" if connected else "Chưa kết nối"
            color = "green" if connected else "red"
            self.sensor_labels[sensor_id]['status'].config(
                text=f"Cảm biến {sensor_id}: {status}",
                foreground=color
            )
            
    def update_sensor_data(self, data):
        sensor_id = data.get('sensor_id')
        if sensor_id in self.sensor_labels:
            # Sensor 3 uses 9-register soil sensor payload
            if sensor_id == 3:
                try:
                    moist = data.get('moisture', '---')
                    temp = data.get('temperature', '---')
                    cond = data.get('conductivity', '---')
                    ph = data.get('ph', '---')
                    n = data.get('nitrogen', '---')
                    p = data.get('phosphate', '---')
                    k = data.get('potassium', '---')
                    sal = data.get('salinity', '---')
                    tds = data.get('tds', '---')
                    
                    # Format display
                    moist_str = f"{moist:.1f}" if isinstance(moist, (int, float)) else str(moist)
                    temp_str = f"{temp:.1f}" if isinstance(temp, (int, float)) else str(temp)
                    cond_str = f"{cond}" if isinstance(cond, (int, float)) else str(cond)
                    ph_str = f"{ph:.1f}" if isinstance(ph, (int, float)) else str(ph)
                    
                    self.sensor_labels[sensor_id]['moist'].config(text=f"Moist: {moist_str}%")
                    self.sensor_labels[sensor_id]['temp'].config(text=f"Temp: {temp_str}°C")
                    self.sensor_labels[sensor_id]['cond'].config(text=f"Cond: {cond_str}")
                    self.sensor_labels[sensor_id]['ph'].config(text=f"pH: {ph_str}")
                    self.sensor_labels[sensor_id]['n'].config(text=f"N: {n}")
                    self.sensor_labels[sensor_id]['p'].config(text=f"P: {p}")
                    self.sensor_labels[sensor_id]['k'].config(text=f"K: {k}")
                    self.sensor_labels[sensor_id]['sal'].config(text=f"Sal: {sal}")
                    self.sensor_labels[sensor_id]['tds'].config(text=f"TDS: {tds}")
                    # Lưu cache dữ liệu để log tổng hợp
                    self.sensor_cache[sensor_id]["data"] = {
                        'moisture': moist,
                        'temperature': temp,
                        'conductivity': cond,
                        'ph': ph,
                        'nitrogen': n,
                        'phosphate': p,
                        'potassium': k,
                        'salinity': sal,
                        'tds': tds
                    }
                    # Append to time-series history for plotting if numeric
                    self._append_hist(sensor_id, {
                        'moisture': moist,
                        'temperature': temp,
                        'conductivity': cond,
                        'ph': ph,
                        'nitrogen': n,
                        'phosphate': p,
                        'potassium': k,
                        'salinity': sal,
                        'tds': tds
                    })
                    
                    # Update TX/RX frames display for Sensor 3
                    if 'tx_frame' in data and 'rx_frame' in data:
                        self.update_txrx_display(sensor_id, data['tx_frame'], data['rx_frame'])
                    
                    self.log(f"Updated sensor {sensor_id}: M={moist_str}, T={temp_str}, pH={ph_str}")
                    self.log_aggregate_row()
                except Exception as e:
                    self.log(f"Error updating sensor {sensor_id}: {e}")
            else:
                # Sensors 1-2: humidity sensors
                self.sensor_labels[sensor_id]['humid'].config(
                    text=f"Độ ẩm: {data.get('humidity', '---')}%"
                )
                self.sensor_labels[sensor_id]['temp'].config(
                    text=f"Nhiệt độ: {data.get('temperature', '---')}°C"
                )
                # Lưu cache dữ liệu để log tổng hợp
                self.sensor_cache[sensor_id]["data"] = {
                    'humidity': data.get('humidity', '---'),
                    'temperature': data.get('temperature', '---')
                }
                self._append_hist(sensor_id, {
                    'humidity': data.get('humidity'),
                    'temperature': data.get('temperature')
                })
                
                # Update TX/RX frames display
                if 'tx_frame' in data and 'rx_frame' in data:
                    self.update_txrx_display(sensor_id, data['tx_frame'], data['rx_frame'])
                
                self.log(f"Updated sensor {sensor_id} data")
                self.log_aggregate_row()

    def update_txrx_display(self, sensor_id, tx_hex, rx_hex):
        """Update TX/RX frame display với giải thích chi tiết từng byte"""
        if sensor_id not in self.txrx_texts:
            return
        
        timestamp = datetime.now().strftime("%H:%M:%S")
        read_count = self.sensor_cache.get(sensor_id, {}).get('read_count', 2)
        
        def format_frame_detailed(hex_str, frame_type):
            """Format Modbus frame với giải thích chi tiết"""
            try:
                raw = bytes.fromhex(hex_str)
            except:
                return f"[{timestamp}] {frame_type}: Invalid hex\n"
            
            if len(raw) < 3:
                return f"[{timestamp}] {frame_type}: Too short\n"
            
            body = raw[:-2]
            received_crc = raw[-2:]
            expected_crc = self.calculate_crc16(body)
            crc_ok = expected_crc == received_crc
            
            lines = []
            lines.append(f"\n{'='*70}")
            lines.append(f"[{timestamp}] {frame_type}")
            lines.append(f"{'='*70}")
            lines.append(f"\nRAW FRAME: {hex_str.upper()}")
            lines.append(f"BYTES: {' '.join(f'{b:02X}' for b in raw)}\n")
            
            slave = body[0]
            func = body[1]
            
            lines.append(f"--- FRAME STRUCTURE (Modbus RTU) ---")
            lines.append(f"[Byte 0] Slave Address: {slave} (0x{slave:02X})")
            
            func_map = {0x03: 'Read Holding Registers', 0x06: 'Write Single Register'}
            func_name = func_map.get(func, 'Unknown')
            lines.append(f"[Byte 1] Function Code: {func} (0x{func:02X}) - {func_name}")
            
            try:
                if func == 0x03:
                    if len(body) == 6:
                        # TX Request
                        start = (body[2] << 8) | body[3]
                        count = (body[4] << 8) | body[5]
                        lines.append(f"[Byte 2] Start Address High: 0x{body[2]:02X}")
                        lines.append(f"[Byte 3] Start Address Low: 0x{body[3]:02X}")
                        lines.append(f"         => Start Register: 0x{start:04X} ({start})")
                        lines.append(f"[Byte 4] Count High: 0x{body[4]:02X}")
                        lines.append(f"[Byte 5] Count Low: 0x{body[5]:02X}")
                        lines.append(f"         => Reading {count} register(s)")
                    else:
                        # RX Response
                        bytecount = body[2]
                        lines.append(f"[Byte 2] Byte Count: {bytecount}")
                        
                        data_bytes = body[3:3+bytecount]
                        regs = []
                        
                        for i in range(0, len(data_bytes), 2):
                            if i+1 < len(data_bytes):
                                reg_num = i // 2
                                high = data_bytes[i]
                                low = data_bytes[i+1]
                                val = (high << 8) | low
                                regs.append(val)
                                
                                lines.append(f"[Byte {3+i}] Reg{reg_num} High: 0x{high:02X}")
                                lines.append(f"[Byte {3+i+1}] Reg{reg_num} Low: 0x{low:02X}")
                                lines.append(f"         => Register{reg_num} = {val} (0x{val:04X})")
                        
                        lines.append(f"\n--- DECODED DATA ---")
                        
                        # Decode based on sensor type (read_count)
                        if read_count >= 9 and len(regs) >= 9:
                            # Soil sensor (9 registers)
                            moisture = regs[0] / 10.0
                            temp_raw = regs[1]
                            if temp_raw & 0x8000:
                                temp_raw = -((~temp_raw & 0xFFFF) + 1)
                            temperature = temp_raw / 10.0
                            conductivity = regs[2]
                            ph = regs[3] / 10.0
                            nitrogen = regs[4]
                            phosphate = regs[5]
                            potassium = regs[6]
                            salinity = regs[7]
                            tds = regs[8]
                            
                            lines.append(f"Moisture: {regs[0]} / 10 = {moisture:.1f}%")
                            lines.append(f"Temperature: {regs[1]} / 10 = {temperature:.1f}°C")
                            lines.append(f"Conductivity: {conductivity} µS/cm")
                            lines.append(f"pH: {regs[3]} / 10 = {ph:.1f}")
                            lines.append(f"Nitrogen: {nitrogen} mg/kg")
                            lines.append(f"Phosphate: {phosphate} mg/kg")
                            lines.append(f"Potassium: {potassium} mg/kg")
                            lines.append(f"Salinity: {salinity}")
                            lines.append(f"TDS: {tds}")
                        elif len(regs) >= 2:
                            # Humidity sensor (2 registers)
                            humi_raw = regs[0]
                            temp_raw = regs[1]
                            humi = humi_raw / 10.0
                            
                            lines.append(f"Humidity: {humi_raw} / 10 = {humi:.1f}%")
                            
                            if temp_raw & 0x8000:
                                temp_signed = -((~temp_raw & 0xFFFF) + 1)
                                temp = temp_signed / 10.0
                                lines.append(f"Temperature: {temp_raw} (negative)")
                                lines.append(f"  => Signed: {temp_signed} / 10 = {temp:.1f}°C")
                            else:
                                temp = temp_raw / 10.0
                                lines.append(f"Temperature: {temp_raw} / 10 = {temp:.1f}°C")
                
                elif func == 0x06:
                    reg = (body[2] << 8) | body[3]
                    val = (body[4] << 8) | body[5]
                    lines.append(f"[Byte 2] Reg Addr High: 0x{body[2]:02X}")
                    lines.append(f"[Byte 3] Reg Addr Low: 0x{body[3]:02X}")
                    lines.append(f"         => Register: 0x{reg:04X} ({reg})")
                    lines.append(f"[Byte 4] Value High: 0x{body[4]:02X}")
                    lines.append(f"[Byte 5] Value Low: 0x{body[5]:02X}")
                    lines.append(f"         => Value: {val} (0x{val:04X})")
                    
                    if reg == 0x07D0:
                        lines.append(f"         => Slave ID Config")
                    elif reg == 0x07D1:
                        baud = {1: 4800, 2: 9600, 3: 19200, 4: 38400}.get(val, '?')
                        lines.append(f"         => Baudrate Config: {baud}")
            
            except Exception as e:
                lines.append(f"Parse error: {e}")
            
            lines.append(f"\n--- CRC CHECK ---")
            lines.append(f"[Byte {len(body)}] CRC Low: 0x{received_crc[0]:02X}")
            lines.append(f"[Byte {len(body)+1}] CRC High: 0x{received_crc[1]:02X}")
            lines.append(f"Received: {received_crc.hex().upper()}")
            lines.append(f"Expected: {expected_crc.hex().upper()}")
            lines.append(f"Status: {'✓ VALID' if crc_ok else '✗ MISMATCH'}")
            
            return "\n".join(lines)
        
        display_text = format_frame_detailed(tx_hex, "TX (Master → Slave)")
        display_text += "\n"
        display_text += format_frame_detailed(rx_hex, "RX (Slave → Master)")
        display_text += "\n\n"
        
        text_widget = self.txrx_texts[sensor_id]
        text_widget.insert(tk.END, display_text)
        text_widget.see(tk.END)
        
        content = text_widget.get("1.0", tk.END)
        if content.count("="*70) > 100:
            lines = content.split("\n")
            text_widget.delete("1.0", tk.END)
            text_widget.insert("1.0", "\n".join(lines[-500:]))
    
    def calculate_crc16(self, data):
        """Calculate Modbus CRC16"""
        crc = 0xFFFF
        for b in data:
            crc ^= b
            for _ in range(8):
                if crc & 0x0001:
                    crc = (crc >> 1) ^ 0xA001
                else:
                    crc >>= 1
        return struct.pack('<H', crc)
    
    def log_aggregate_row(self):
        """Ghi một dòng log tổng hợp theo chiều ngang cho S1 | S2 | S3."""
        def fmt_num(v, unit="", digits=1):
            try:
                if isinstance(v, (int, float)):
                    return f"{v:.{digits}f}{unit}"
                # string số dạng '---' hoặc đã có đơn vị
                return f"{v}{unit if (isinstance(v,(int,float)) and unit) else ''}"
            except Exception:
                return str(v)

        s1 = self.sensor_cache.get(1, {}).get('data') or {}
        s2 = self.sensor_cache.get(2, {}).get('data') or {}
        s3 = self.sensor_cache.get(3, {}).get('data') or {}

        s1_h = fmt_num(s1.get('humidity', '---'), '%')
        s1_t = fmt_num(s1.get('temperature', '---'), '°C')
        s2_h = fmt_num(s2.get('humidity', '---'), '%')
        s2_t = fmt_num(s2.get('temperature', '---'), '°C')

        s3_m = fmt_num(s3.get('moisture', '---'), '%')
        s3_t = fmt_num(s3.get('temperature', '---'), '°C')
        s3_ph = fmt_num(s3.get('ph', '---'), '', 1)
        s3_c = s3.get('conductivity', '---')
        s3_n = s3.get('nitrogen', '---')
        s3_p = s3.get('phosphate', '---')
        s3_k = s3.get('potassium', '---')
        s3_sal = s3.get('salinity', '---')
        s3_tds = s3.get('tds', '---')

        line = (
            f"S1[H={s1_h} T={s1_t}] | "
            f"              S2[H={s2_h} T={s2_t}] | "
            f"              S3[M={s3_m} T={s3_t} pH={s3_ph} Cond={s3_c} N={s3_n} P={s3_p} K={s3_k} Sal={s3_sal} TDS={s3_tds}]"
        )
        self.log(line)

    # ===== Helpers for plotting =====
    def _append_hist(self, sensor_id, values: dict):
        """Append numeric values to history with timestamp in seconds since start."""
        t = time.time() - self.start_time
        h = self.history.get(sensor_id)
        if not h:
            return
        # Ensure time array increments
        if len(h["t"]) == 0 or t > h["t"][-1]:
            h["t"].append(t)
        else:
            # If same timestamp occurs, nudge slightly to keep monotonic
            t = h["t"][-1] + 1e-3
            h["t"].append(t)

        for k, v in values.items():
            if k in h:
                if isinstance(v, (int, float)):
                    h[k].append(float(v))
                else:
                    h[k].append(None)

        # Trim history to max_points
        for key in list(h.keys()):
            if isinstance(h[key], list) and len(h[key]) > self.max_points:
                h[key] = h[key][-self.max_points:]

    def refresh_plots(self):
        """Periodic redraw of matplotlib charts."""
        try:
            if MATPLOTLIB_AVAILABLE:
                # Sensor 1
                t1 = self.history[1]["t"]
                h1 = self.history[1]["humidity"]
                tt1 = self.history[1]["temperature"]
                self.line_s1_h.set_data(t1, [x for x in h1 if (x is None) or isinstance(x, float)])
                self.line_s1_t.set_data(t1, [x for x in tt1 if (x is None) or isinstance(x, float)])
                if t1:
                    self.ax_s1.set_xlim(max(0, t1[0]), t1[-1])
                self.ax_s1.relim(); self.ax_s1.autoscale_view(scalex=False, scaley=True)
                self.ax_s1_t.relim(); self.ax_s1_t.autoscale_view(scalex=False, scaley=True)

                # Sensor 2
                t2 = self.history[2]["t"]
                h2 = self.history[2]["humidity"]
                tt2 = self.history[2]["temperature"]
                self.line_s2_h.set_data(t2, [x for x in h2 if (x is None) or isinstance(x, float)])
                self.line_s2_t.set_data(t2, [x for x in tt2 if (x is None) or isinstance(x, float)])
                if t2:
                    self.ax_s2.set_xlim(max(0, t2[0]), t2[-1])
                self.ax_s2.relim(); self.ax_s2.autoscale_view(scalex=False, scaley=True)
                self.ax_s2_t.relim(); self.ax_s2_t.autoscale_view(scalex=False, scaley=True)

                if hasattr(self, 'canvas_s12'):
                    self.canvas_s12.draw_idle()

                # Sensor 3 metrics
                t3 = self.history[3]["t"]
                for key, (ax, line) in self.lines_s3.items():
                    y = self.history[3][key]
                    line.set_data(t3, [x for x in y if (x is None) or isinstance(x, float)])
                    if t3:
                        ax.set_xlim(max(0, t3[0]), t3[-1])
                    ax.relim(); ax.autoscale_view(scalex=False, scaley=True)

                if hasattr(self, 'canvas_s3'):
                    self.canvas_s3.draw_idle()
        finally:
            # schedule next refresh
            self.root.after(2000, self.refresh_plots)
    
    def write_register(self):
        try:
            sensor_id = int(self.sensor_id.get())
            reg_addr_input = self.reg_addr.get()
            value = int(self.value.get())
            
            # 🔧 CHUYỂN ĐỔI HEX SANG INT
            if reg_addr_input.startswith("0x") or reg_addr_input.startswith("0X"):
                reg_addr = int(reg_addr_input, 16)
            else:
                reg_addr = int(reg_addr_input)
            
            if sensor_id in self.sensor_cache:
                conn = self.sensor_cache[sensor_id]["conn"]
                if conn:
                    # 🔧 GỬI LỆNH WRITE_REGISTER ĐẾN CLIENT
                    command = {
                        "command": "write_register",
                        "sensor_id": sensor_id,
                        "register": reg_addr,
                        "value": value,
                        "timestamp": datetime.now().isoformat()
                    }
                    conn.sendall(json.dumps(command).encode())
                    
                    # 🔧 LOG CHI TIẾT THEO LOẠI THANH GHI
                    if reg_addr == 0x07D0:
                        self.log(f"✅ Gửi lệnh ghi Slave ID tới Sensor {sensor_id}: Giá trị = {value}")
                    elif reg_addr == 0x07D1:
                        self.log(f"✅ Gửi lệnh ghi Baudrate tới Sensor {sensor_id}: Giá trị = {value}")
                    else:
                        self.log(f"✅ Gửi lệnh ghi tới Sensor {sensor_id}: Reg=0x{reg_addr:04X}, Giá trị = {value}")
                    
                    messagebox.showinfo("Success", f"Write command sent to sensor {sensor_id}\nReg=0x{reg_addr:04X}, Value={value}")
                else:
                    messagebox.showwarning("Warning", f"Sensor {sensor_id} not connected")
                    self.log(f"❌ Sensor {sensor_id} not connected")
            else:
                messagebox.showwarning("Warning", "Invalid sensor ID")
                self.log(f"❌ Invalid sensor ID: {sensor_id}")
                
        except ValueError as e:
            messagebox.showerror("Error", f"Invalid input values: {str(e)}")
            self.log(f"❌ Invalid input: {str(e)}")
        except Exception as e:
            messagebox.showerror("Error", f"Write error: {str(e)}")
            self.log(f"❌ Write error: {str(e)}")

def main():
    root = tk.Tk()
    app = ServerGUI(root)
    root.protocol("WM_DELETE_WINDOW", lambda: (app.stop_server(), root.destroy()))
    root.mainloop()

if __name__ == "__main__":
    main()