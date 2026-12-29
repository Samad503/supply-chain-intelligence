"""Run both services with one command. Ctrl+C stops both."""
from pathlib import Path
import os, sys, subprocess, socket, time
import requests

here=Path(__file__).resolve().parent
if __name__=='__main__':
    for port in (8000,8501):
        with socket.socket() as sock:
            if sock.connect_ex(('127.0.0.1',port))==0:
                raise SystemExit(f'Port {port} is busy. Stop its existing server before launching.')
    os.environ.setdefault('LOKY_MAX_CPU_COUNT','2')
    jobs=[]
    def start(*args):
        jobs.append(subprocess.Popen([sys.executable,'-m',*args],cwd=here))
    try:
        start('uvicorn','api:app','--host','127.0.0.1','--port','8000')
        for _ in range(90):
            if jobs[0].poll() is not None:
                raise SystemExit('API stopped. See the error above.')
            try:
                response=requests.get('http://127.0.0.1:8000/health',timeout=180)
                if not response.ok:
                    raise SystemExit('Check notebook exports: '+response.text)
                break
            except requests.ConnectionError:
                time.sleep(1)
        else:
            raise SystemExit('API did not start in time.')
        print('Dashboard: http://127.0.0.1:8501   API: http://127.0.0.1:8000/docs',flush=True)
        start('streamlit','run','dashboard.py','--server.address=127.0.0.1','--server.port=8501',
              '--browser.gatherUsageStats=false','--server.headless=true')
        while all(job.poll() is None for job in jobs):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for job in jobs:
            if job.poll() is None:
                job.terminate()
        for job in jobs:
            try:
                job.wait(timeout=6)
            except subprocess.TimeoutExpired:
                job.kill()
