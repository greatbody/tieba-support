import time
from playwright.sync_api import sync_playwright
import subprocess
import pymongo
client = pymongo.MongoClient('localhost', 27017)
db = client["zzdpt"]
collection = db["shuju"]
path = r'C:\Users\林\AppData\Local\Google\Chrome\Application\chrome.exe'
params = "--remote-debugging-port=7899"
cmd = f'"{path}" {params}'
subprocess.Popen(cmd)
time.sleep(2)

with sync_playwright() as pw:
    browser = pw.chromium.connect_over_cdp('http://127.0.0.1:7899')
    context = browser.contexts[0]
    page = context.pages[0]
    page.goto('https://www.spolicy.com/')
    page.wait_for_timeout(6000)

    time.sleep(1)
    page.locator('//*[@id="app"]/div/header/div/div[2]/button[1]/span[2]/span').click()
    time.sleep(1)
    page.locator('//*[@id="q-portal--dialog--1"]/div/div[2]/div/div/div[1]/div[2]/label/div/div/div').fill('数字经济')
    time.sleep(1)
    page.locator('//*[@id="q-portal--dialog--1"]/div/div[2]/div/div/div[1]/button/span[2]/span').click()
    time.sleep(5)
    page.mouse.wheel(0, 1700)
    time.sleep(2)
    page.locator('//*[@id="app"]/div/div/main/div[3]/div/button/span[2]/span').click()
    time.sleep(2)
    page.mouse.wheel(0, 1700)
    page.locator('//*[@id="app"]/div/div/main/div[3]/div/div[4]/div[2]/div/button[5]').click()
    time.sleep(2)
    page.locator('//*[@id="f_edd7b245-5aff-4fdd-9297-8303fc02b390"]').fill('shoujihao')
    time.sleep(1)
    page.locator('//*[@id="f_62c35dd1-2982-4ad2-9cff-5bccd281e667"]').fill('mima')
    page.locator('//*[@id="q-portal--dialog--2"]/div/div/div/div[3]/div/div/form/button/span[2]').click()


    for i in range(10):
        page.mouse.wheel(0, 1700)
        time.sleep(2)
        page.locator('//*[@id="app"]/div/div/main/div[3]/div/div[4]/div[2]/div/button[5]').click()

        li_list = page.locator('//*[@id="app"]/div/div/main/div[3]/div').all()
        for li in li_list:
            title = li.locator('xpath=./a[1]/div[1]').inner_text()
            neirong = li.locator('xpath=./a[1]/div[2]').inner_text()
            fabu = li.locator('xpath=./div[1]/div/span[1]').inner_text()
            jishu = li.locator('xpath=./div[3]/div/div[1]/div/span[2]').inner_text()
            shujian = li.locator('xpath=./div[3]/div/div[1]/div/span[3]').inner_text()
            print(title, neirong, fabu, jishu, shujian)
            page.wait_for_timeout(1000)
            page.mouse.wheel(0, 1700)
            next_button = page.locator('//*[@id="app"]/div/div/main/div[3]/div/div[4]/div[2]/div/button[5]').click()
            dit={
                'title':title,
                'neirong':neirong,
                'fabu':fabu,
                'jishu':jishu,
                'shujian':shujian
            }
        if next.count() != 0:
            next.click()
        else:
            print("没有下一页了")
    input("...")
    browser.close()
    collection.insert_one(dit)
    client.close()