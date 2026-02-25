import requests
import time
import feedparser
import sys
import re

# 设置请求超时时间
TIMEOUT = 15

# RSS源列表 - Truth Social 归档站
RSS_SOURCES = [
    "https://www.trumpstruth.org/feed",
]

def clean_html_tags(text):
    """清理HTML标签"""
    clean = re.sub(r'<[^>]+>', '', text)
    clean = clean.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
    return re.sub(r'\s+', ' ', clean).strip()

def test_connection_requests(url):
    """使用requests测试连接"""
    try:
        response = requests.get(url, timeout=TIMEOUT)
        return response.status_code, response.elapsed.total_seconds(), len(response.content)
    except Exception as e:
        return f"错误: {str(e)}", None, None

def test_feed_parser(url):
    """使用feedparser测试RSS解析"""
    try:
        start_time = time.time()
        feed = feedparser.parse(url)
        elapsed = time.time() - start_time
        
        if feed.entries:
            return f"成功: {len(feed.entries)}条目", elapsed, len(feed.entries)
        else:
            return "成功但无条目", elapsed, 0
    except Exception as e:
        return f"错误: {str(e)}", None, None

def main():
    print("测试 Truth Social RSS 源连接性\n")
    
    print("=== 连接测试 ===")
    
    success_count = 0
    for url in RSS_SOURCES:
        print(f"\n源: {url}")
        
        # 测试requests连接
        req_result, req_time, req_size = test_connection_requests(url)
        if isinstance(req_result, int):
            print(f"  HTTP状态码: {req_result} (耗时: {req_time:.2f}s, 大小: {req_size}字节)")
        else:
            print(f"  HTTP连接: {req_result}")
        
        # 测试feedparser解析
        feed_result, feed_time, feed_size = test_feed_parser(url)
        if feed_time:
            print(f"  RSS解析: {feed_result} (耗时: {feed_time:.2f}s)")
        else:
            print(f"  RSS解析: {feed_result}")
        
        # 如果解析成功，显示最新几条帖文
        if isinstance(feed_result, str) and feed_result.startswith("成功") and feed_size > 0:
            success_count += 1
            feed = feedparser.parse(url)
            print(f"\n  最近3条帖文:")
            for i, entry in enumerate(feed.entries[:3]):
                title = entry.get('title', '无标题')
                pub_date = entry.get('published', '未知时间')
                link = entry.get('link', '')
                print(f"  [{i+1}] {title}")
                print(f"      时间: {pub_date}")
                print(f"      链接: {link}")
    
    print(f"\n=== 测试总结 ===")
    print(f"成功连接: {success_count}/{len(RSS_SOURCES)} 个RSS源")
    
    if success_count == 0:
        print("\n❌ RSS源连接失败！请检查网络连接。")
    else:
        print(f"\n✅ {success_count}个RSS源连接成功！数据获取正常。")
        
if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n测试被用户中断")
        sys.exit(0)