"""
Seedance 2.0 可视化操作界面
基于 Flask 的本地 Web 应用，调用火山引擎 Ark API 生成视频

使用方法:
1. pip3 install flask requests
2. python3 app.py
3. 打开浏览器访问 http://localhost:5001
"""

import os
import json
import time
import base64
import uuid
import threading
from datetime import datetime
from pathlib import Path

from flask import Flask, render_template, request, jsonify, send_file

import requests as http_requests

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 200 * 1024 * 1024  # 200MB max upload

# ==================== 配置 ====================
ARK_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
DOWNLOADS_DIR = Path(__file__).parent / "downloads"
DOWNLOADS_DIR.mkdir(exist_ok=True)

# 存储任务状态 (内存中，重启后丢失)
tasks_store = {}

# 可选的模型列表
MODELS = {
    "doubao-seedance-2-0-260128": "Seedance 2.0 (全能)",
    "doubao-seedance-2-0-fast-260128": "Seedance 2.0 Fast (快速)",
}


# ==================== 路由 ====================

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/generate", methods=["POST"])
def generate():
    """提交视频生成任务"""
    data = request.get_json()
    api_key = data.get("api_key", "").strip()
    if not api_key:
        return jsonify({"error": "请输入 API Key"}), 400

    model = data.get("model", "doubao-seedance-2-0-260128")
    prompt = data.get("prompt", "").strip()
    if not prompt:
        return jsonify({"error": "请输入提示词"}), 400

    # 判断生成模式
    ui_mode = data.get("ui_mode", "text")  # text, frame, multi

    # 构建 content 数组
    content = []
    content.append({"type": "text", "text": prompt})

    if ui_mode == "frame":
        # 首尾帧模式：只加首帧和尾帧图片
        first_frame = data.get("first_frame")
        if first_frame:
            content.append({
                "type": "image_url",
                "image_url": {"url": first_frame},
                "sub_type": "first_frame"
            })

        last_frame = data.get("last_frame")
        if last_frame:
            content.append({
                "type": "image_url",
                "image_url": {"url": last_frame},
                "sub_type": "last_frame"
            })

    elif ui_mode == "multi":
        # 多模态参考模式：加参考图片、视频、音频
        images = data.get("images", [])
        for img in images[:9]:
            content.append({
                "type": "image_url",
                "image_url": {"url": img}
            })

        videos = data.get("videos", [])
        for vid in videos[:3]:
            content.append({
                "type": "video_url",
                "video_url": {"url": vid}
            })

        audios = data.get("audios", [])
        for aud in audios[:3]:
            content.append({
                "type": "audio_url",
                "audio_url": {"url": aud}
            })

    # 构建请求体
    body = {
        "model": model,
        "content": content,
    }

    # 根据模式设置 mode 参数
    if ui_mode == "frame":
        body["mode"] = "first_last_frames"
    elif ui_mode == "multi":
        body["mode"] = "omni_reference"

    # 可选参数
    ratio = data.get("ratio", "16:9")
    if ratio:
        body["ratio"] = ratio

    duration = data.get("duration")
    if duration:
        body["duration"] = int(duration)

    resolution = data.get("resolution", "1080p")
    if resolution:
        body["resolution"] = resolution

    watermark = data.get("watermark", False)
    body["watermark"] = watermark

    generate_audio = data.get("generate_audio", False)
    if generate_audio:
        body["generate_audio"] = True

    return_last_frame = data.get("return_last_frame", False)
    if return_last_frame:
        body["return_last_frame"] = True

    # 调用 Volcengine Ark API
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        resp = http_requests.post(
            f"{ARK_BASE_URL}/contents/generations/tasks",
            headers=headers,
            json=body,
            timeout=60,
        )

        if resp.status_code != 200:
            error_msg = resp.text
            try:
                error_json = resp.json()
                error_msg = error_json.get("error", {}).get("message", resp.text)
            except Exception:
                pass
            return jsonify({
                "error": f"API 调用失败 (HTTP {resp.status_code}): {error_msg}",
                "raw_response": resp.text[:2000],
            }), resp.status_code

        result = resp.json()
        task_id = result.get("id", str(uuid.uuid4()))

        # 存储任务信息
        tasks_store[task_id] = {
            "id": task_id,
            "status": result.get("status", "queued"),
            "created_at": datetime.now().isoformat(),
            "prompt": prompt[:100],
            "model": model,
            "ratio": ratio,
            "duration": duration,
            "raw_response": result,
            "video_url": None,
            "local_video": None,
            "last_frame_url": None,
        }

        return jsonify({
            "task_id": task_id,
            "status": result.get("status", "queued"),
            "message": "任务已提交，正在生成中...",
            "raw_response": result,
        })

    except http_requests.exceptions.Timeout:
        return jsonify({"error": "API 请求超时，请重试"}), 504
    except http_requests.exceptions.ConnectionError:
        return jsonify({"error": "无法连接到 Volcengine API，请检查网络"}), 502
    except Exception as e:
        return jsonify({"error": f"请求失败: {str(e)}"}), 500


@app.route("/api/task/<task_id>", methods=["POST"])
def query_task(task_id):
    """查询任务状态"""
    data = request.get_json()
    api_key = data.get("api_key", "").strip()
    if not api_key:
        return jsonify({"error": "请输入 API Key"}), 400

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        resp = http_requests.get(
            f"{ARK_BASE_URL}/contents/generations/tasks/{task_id}",
            headers=headers,
            timeout=30,
        )

        if resp.status_code != 200:
            return jsonify({
                "error": f"查询失败 (HTTP {resp.status_code})",
                "raw_response": resp.text[:2000],
            }), resp.status_code

        result = resp.json()
        status = result.get("status", "unknown")

        # 更新本地任务存储
        if task_id in tasks_store:
            tasks_store[task_id]["status"] = status
            tasks_store[task_id]["raw_response"] = result

        response_data = {
            "task_id": task_id,
            "status": status,
            "raw_response": result,
        }

        # 如果成功，提取视频 URL
        if status == "succeeded":
            video_url = None
            last_frame_url = None

            # 尝试从不同位置提取视频 URL
            if "output" in result:
                video_url = result["output"].get("video_url")
                last_frame_url = result["output"].get("last_frame_url")
            if "content" in result and isinstance(result["content"], dict):
                video_url = video_url or result["content"].get("video_url")
                last_frame_url = last_frame_url or result["content"].get("last_frame_url")
            # 也检查顶层
            video_url = video_url or result.get("video_url")

            response_data["video_url"] = video_url
            response_data["last_frame_url"] = last_frame_url

            if task_id in tasks_store:
                tasks_store[task_id]["video_url"] = video_url
                tasks_store[task_id]["last_frame_url"] = last_frame_url

        elif status == "failed":
            error = result.get("error", {})
            if isinstance(error, dict):
                response_data["error_message"] = error.get("message", "生成失败")
            else:
                response_data["error_message"] = str(error)

        return jsonify(response_data)

    except Exception as e:
        return jsonify({"error": f"查询失败: {str(e)}"}), 500


@app.route("/api/download", methods=["POST"])
def download_video():
    """下载视频到本地"""
    data = request.get_json()
    video_url = data.get("video_url")
    task_id = data.get("task_id", str(uuid.uuid4())[:8])

    if not video_url:
        return jsonify({"error": "缺少视频 URL"}), 400

    try:
        resp = http_requests.get(video_url, timeout=120, stream=True)
        if resp.status_code != 200:
            return jsonify({"error": f"下载失败 (HTTP {resp.status_code})"}), 500

        filename = f"seedance_{task_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
        filepath = DOWNLOADS_DIR / filename

        with open(filepath, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)

        if task_id in tasks_store:
            tasks_store[task_id]["local_video"] = str(filepath)

        return jsonify({
            "message": f"视频已保存到: {filepath}",
            "filename": filename,
            "path": str(filepath),
        })

    except Exception as e:
        return jsonify({"error": f"下载失败: {str(e)}"}), 500


@app.route("/api/serve/<filename>")
def serve_video(filename):
    """提供本地视频文件访问"""
    filepath = DOWNLOADS_DIR / filename
    if filepath.exists():
        return send_file(filepath, mimetype="video/mp4")
    return jsonify({"error": "文件不存在"}), 404


@app.route("/api/tasks")
def list_tasks():
    """列出所有任务"""
    sorted_tasks = sorted(
        tasks_store.values(),
        key=lambda x: x.get("created_at", ""),
        reverse=True,
    )
    return jsonify(sorted_tasks[:50])


# ==================== 启动 ====================

if __name__ == "__main__":
    print("\n" + "=" * 50)
    print("  Seedance 2.0 可视化操作界面")
    print("=" * 50)
    print(f"\n  请在浏览器中打开: http://localhost:8080")
    print(f"  视频保存目录: {DOWNLOADS_DIR.absolute()}")
    print(f"\n  按 Ctrl+C 停止服务")
    print("=" * 50 + "\n")

    app.run(host="0.0.0.0", port=8080, debug=True)
