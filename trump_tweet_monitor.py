import os
import time
import logging
import random
from datetime import datetime
import re
import requests
from dotenv import load_dotenv
import feedparser
import urllib.request
from urllib.error import HTTPError

# 设置日志记录
logging.basicConfig(
    filename='trump_monitor.log',
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

# 加载环境变量
load_dotenv()

# PushPlus 配置
PUSHPLUS_TOKEN = os.getenv('PUSHPLUS_TOKEN', '')
PUSHPLUS_TOPIC = os.getenv('PUSHPLUS_TOPIC', '')  # 群组编码
PUSHPLUS_API_URL = 'http://www.pushplus.plus/send'

# 代理设置（truthsocial 源通常无需代理，如需要可开启）
USE_PROXY = False  # 是否使用代理
PROXY_HOST = '127.0.0.1'  # 代理主机
PROXY_PORT = 7890  # 代理端口 (Clash默认端口)

# 请求频率控制
MIN_REQUEST_INTERVAL = 60  # 最短请求间隔（秒）
JITTER_RANGE = 30  # 随机抖动范围（秒）
last_request_time = {}  # 记录每个URL的上次请求时间

# RSS 源地址 - Truth Social 归档站（主源，稳定可靠）
TRUMP_RSS_URL = "https://www.trumpstruth.org/feed"
# 备用RSS源
BACKUP_RSS_URLS = [
    "https://www.trumpstruth.org/feed",  # 主源重试
]

# 设置代理
def setup_proxy():
    if USE_PROXY:
        logging.info(f"设置HTTP代理: {PROXY_HOST}:{PROXY_PORT}")
        
        # 为requests设置代理
        global proxies
        proxies = {
            'http': f'http://{PROXY_HOST}:{PROXY_PORT}',
            'https': f'http://{PROXY_HOST}:{PROXY_PORT}'
        }
        
        # 为urllib和feedparser设置代理
        proxy_handler = urllib.request.ProxyHandler({
            'http': f'http://{PROXY_HOST}:{PROXY_PORT}',
            'https': f'http://{PROXY_HOST}:{PROXY_PORT}'
        })
        opener = urllib.request.build_opener(proxy_handler)
        urllib.request.install_opener(opener)
        
        logging.info("代理设置完成")
    else:
        logging.info("未启用代理，直接连接")

def send_to_pushplus(text, title="特朗普 Truth Social 监控"):
    """发送消息到 PushPlus"""
    data = {
        "token": PUSHPLUS_TOKEN,
        "title": title,
        "content": text,
        "topic": PUSHPLUS_TOPIC,  # 群组编码，发送给群组内所有成员
        "template": "txt"  # 使用纯文本模板
    }
    try:
        # PushPlus 不需要代理，直接发送
        response = requests.post(PUSHPLUS_API_URL, json=data)
        result = response.json()
        
        if result.get('code') == 200:
            logging.info(f"消息发送成功，流水号: {result.get('data')}")
            print(f"消息发送成功，流水号: {result.get('data')}")
            return True
        else:
            logging.error(f"发送消息失败: {result.get('msg')}")
            print(f"发送消息失败: {result.get('msg')}")
            return False
    except Exception as e:
        logging.error(f"发送消息异常: {str(e)}")
        print(f"发送消息异常: {str(e)}")
        return False

def clean_html_tags(text):
    """清理HTML标签，提取纯文本"""
    # 移除HTML标签
    clean = re.sub(r'<[^>]+>', '', text)
    # 处理HTML实体
    clean = clean.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
    clean = clean.replace('&quot;', '"').replace('&#39;', "'")
    # 清理多余空白
    clean = re.sub(r'\s+', ' ', clean).strip()
    return clean

def format_tweet_message(entry):
    """格式化推文消息"""
    link = entry.get('link', '')
    title = entry.get('title', '')
    published = entry.get('published', '')
    
    # 清理description中的HTML标签
    description = entry.get('description', '') or entry.get('summary', '')
    content = clean_html_tags(description) if description else title
    
    # 如果content和title重复，只显示一个
    display_content = content if content else title
    
    return f"""特朗普发布Truth Social：
时间：{published}
内容：{display_content}
链接：{link}"""

def respect_rate_limit(url):
    """尊重请求速率限制"""
    current_time = time.time()
    
    # 检查是否需要等待
    if url in last_request_time:
        elapsed = current_time - last_request_time[url]
        wait_time = MIN_REQUEST_INTERVAL - elapsed
        
        # 添加随机抖动以避免请求同步
        jitter = random.randint(0, JITTER_RANGE)
        wait_time += jitter
        
        if wait_time > 0:
            logging.info(f"等待 {wait_time:.1f} 秒以尊重请求速率限制 ({url})")
            time.sleep(wait_time)
    
    # 更新上次请求时间
    last_request_time[url] = time.time()

def parse_rss_with_proxy(url):
    """使用代理解析RSS"""
    try:
        # 尊重请求速率限制
        respect_rate_limit(url)
        
        logging.info(f"尝试获取RSS: {url}")
        if USE_PROXY:
            try:
                # 使用urllib创建带代理的请求
                req = urllib.request.Request(url)
                # 添加User-Agent头以伪装成浏览器
                req.add_header('User-Agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36')
                # 设置较短的超时时间，避免长时间阻塞
                with urllib.request.urlopen(req, timeout=15) as response:
                    rss_content = response.read()
                
                # 使用内容手动解析
                feed = feedparser.parse(rss_content)
                # 确保feed是一个有效的对象
                if not hasattr(feed, 'entries'):
                    logging.warning(f"RSS源 {url} 返回的对象没有entries属性")
                    # 创建一个空的entries列表
                    feed.entries = []
                return feed
            except HTTPError as e:
                if e.code == 429:
                    logging.warning(f"RSS源 {url} 返回429 Too Many Requests，将此源暂时标记为不可用")
                    # 记录更长的冷却时间
                    last_request_time[url] = time.time() + 3600  # 设置1小时冷却
                    raise Exception(f"请求过多(429): {url}")
                else:
                    logging.error(f"HTTP错误: {e.code} {e.reason} - {url}")
                    raise
        else:
            # 不使用代理时直接调用，也设置超时
            feed = feedparser.parse(url, timeout=15)
            # 确保feed是一个有效的对象
            if not hasattr(feed, 'entries'):
                logging.warning(f"RSS源 {url} 返回的对象没有entries属性")
                # 创建一个空的entries列表
                feed.entries = []
            return feed
    except Exception as e:
        logging.error(f"代理获取RSS异常 ({url}): {str(e)}")
        # 返回一个有空entries列表的对象
        empty_feed = feedparser.FeedParserDict()
        empty_feed.entries = []
        return empty_feed

def get_entry_id(entry):
    """安全获取条目的唯一标识（兼容 id / guid / link）"""
    return entry.get('id', '') or entry.get('guid', '') or entry.get('link', '')

def push_recent_tweets(count=3):
    """推送最近的推文"""
    logging.info(f"尝试获取最近{count}条推文")
    
    # 尝试主RSS源
    feed = parse_rss_with_proxy(TRUMP_RSS_URL)
    
    # 检查RSS源是否有效
    if not feed.entries:
        logging.warning("主RSS源未返回任何条目")
        
        # 尝试备用RSS源
        for backup_url in BACKUP_RSS_URLS:
            logging.info(f"尝试备用RSS源: {backup_url}")
            feed = parse_rss_with_proxy(backup_url)
            if feed.entries:
                logging.info(f"备用源 {backup_url} 成功获取到 {len(feed.entries)} 条帖文")
                break
        
        if not feed.entries:
            logging.error("所有RSS源均未返回数据")
            send_to_pushplus("⚠️ 未能获取到特朗普的最近帖文，所有RSS源均无返回")
            return None
    else:
        logging.info(f"成功获取到 {len(feed.entries)} 条帖文")
    
    # 只取前count条或者全部（如果少于count条）
    entries = feed.entries[:min(count, len(feed.entries))]
    
    # 发送汇总消息
    send_to_pushplus(f"📋 特朗普最近{len(entries)}条Truth Social帖文汇总：")
    
    # 逐条发送
    for entry in entries:
        send_to_pushplus(format_tweet_message(entry))
        entry_id = get_entry_id(entry)
        logging.info(f"推送帖文: {entry_id}")
        time.sleep(1)  # 短暂延迟避免消息太快
    
    # 返回最新帖文的ID用于后续检查
    if feed.entries:
        latest_id = get_entry_id(feed.entries[0])
        logging.info(f"最新帖文ID: {latest_id}")
        return latest_id
    return None

def get_working_rss_source():
    """尝试获取所有可用的RSS源，返回第一个工作的源"""
    # 先尝试主源
    sources = [TRUMP_RSS_URL] + BACKUP_RSS_URLS
    
    for source in sources:
        try:
            feed = parse_rss_with_proxy(source)
            if feed.entries:
                return source, feed
        except Exception as e:
            logging.warning(f"源 {source} 不可用: {str(e)}")
    
    return None, None

def main():
    # 设置代理
    setup_proxy()
    
    # 发送启动通知
    start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    proxy_info = f"代理设置: {'启用' if USE_PROXY else '禁用'}"
    startup_msg = f"🤖 特朗普 Truth Social 监控机器人已启动\n启动时间：{start_time}\n{proxy_info}\n数据源：trumpstruth.org\n监控频率：每5分钟检查一次"
    logging.info(startup_msg)
    send_to_pushplus(startup_msg)
    print("已发送启动通知")
    
    # 推送最近三条帖文并获取最新的帖文ID
    logging.info("正在获取最近三条帖文...")
    print("正在获取最近三条帖文...")
    last_entry_id = push_recent_tweets(3)
    logging.info(f"初始帖文ID: {last_entry_id}")
    print(f"初始帖文ID: {last_entry_id}")
    
    retry_count = 0
    last_error_time = None
    max_retry_interval = 3600  # 最长重试间隔为1小时
    
    # 用于追踪可用源的变量
    current_source = TRUMP_RSS_URL
    
    while True:
        try:
            logging.info(f"检查新推文 (源: {current_source})...")
            
            # 尝试当前源
            feed = parse_rss_with_proxy(current_source)
            
            # 检查是否需要切换源
            if not feed.entries:
                logging.warning(f"当前源 {current_source} 未返回数据，尝试查找可用源...")
                new_source, feed = get_working_rss_source()
                
                if new_source:
                    if new_source != current_source:
                        logging.info(f"切换到新源: {new_source}")
                        current_source = new_source
                else:
                    logging.error("所有RSS源均不可用")
                    raise Exception("所有RSS源均不可用")
            
            # 重置重试计数
            if hasattr(feed, 'entries') and feed.entries:
                retry_count = 0
                
                latest_entry = feed.entries[0]
                
                # 如果是新帖文
                latest_id = get_entry_id(latest_entry)
                if last_entry_id != latest_id:
                    new_tweet_msg = f"发现新帖文: {latest_entry.get('title', '')}"
                    logging.info(new_tweet_msg)
                    print(new_tweet_msg)
                    send_to_pushplus(format_tweet_message(latest_entry))
                    last_entry_id = latest_id
                    logging.info(f"更新最新帖文ID: {last_entry_id}")
                else:
                    logging.info("没有新帖文")
            else:
                logging.warning("RSS源未返回任何条目")
                
                # 每24小时发送一次状态报告
                current_hour = datetime.now().hour
                if current_hour == 9:  # 每天上午9点
                    status_msg = f"📊 监控状态报告: RSS源目前未返回任何帖文，但监控服务正常运行中"
                    logging.info(status_msg)
                    send_to_pushplus(status_msg)
            
            # 每5分钟检查一次，添加随机抖动
            check_interval = 300 + random.randint(0, 60)  # 5-6分钟
            logging.info(f"休眠{check_interval}秒...")
            time.sleep(check_interval)
            
        except Exception as e:
            # 记录错误
            error_msg = f"❌ 发生错误: {str(e)}"
            logging.error(error_msg)
            print(error_msg)
            
            # 限制错误消息发送频率
            current_time = time.time()
            if last_error_time is None or (current_time - last_error_time) > 3600:  # 至少间隔1小时
                send_to_pushplus(error_msg)
                last_error_time = current_time
            
            # 使用指数退避策略
            retry_count += 1
            retry_delay = min(60 * (2 ** (retry_count - 1)), max_retry_interval)  # 指数递增，但最多1小时
            
            logging.info(f"等待 {retry_delay} 秒后重试 (第 {retry_count} 次重试)")
            time.sleep(retry_delay)  # 发生错误时使用指数退避重试

if __name__ == "__main__":
    main()