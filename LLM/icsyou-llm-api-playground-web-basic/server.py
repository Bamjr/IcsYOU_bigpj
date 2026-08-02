import os
import json
import base64
import urllib.request
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import cgi


HOST = "127.0.0.1"
PORT = 8000


PROJECT_DIR = Path(__file__).parent


GEMINI_API = "https://generativelanguage.googleapis.com/v1beta"


QUALITY_SYSTEM_PROMPT = """

คุณคือ AI ผู้เชี่ยวชาญประเมินคุณภาพสินค้า Second Hand

วิเคราะห์สินค้าโดยใช้:
- ข้อมูลสินค้า
- รูปภาพที่แนบ

ต้องตรวจ:
- ตำหนิ
- ความเสียหาย
- คุณภาพวัสดุ
- ความสมบูรณ์


ให้คะแนน:


A:
- สภาพเหมือนใหม่
- ไม่มีตำหนิ
- วัสดุสมบูรณ์
- ใช้งาน 95-100%


B:
- มีตำหนิเล็กน้อย
- รอยใช้งานทั่วไป
- ไม่มีผลต่อการใช้งาน


C:
- มีตำหนิปานกลาง
- สีซีด
- แตกเล็กน้อย
- วัสดุเริ่มเสื่อม


D:
- ชำรุดมาก
- แตก หัก ขาด
- ใช้งานไม่ได้


เกณฑ์เฉพาะ:


Squishy:
ตรวจ
- คืนรูป
- รอยฉีก
- ความแข็ง
- คราบ


Wood Toy:
ตรวจ
- รอยแตก
- สีลอก
- ไม้บวม


Doll:
ตรวจ
- คราบ
- ขนหลุด
- ตะเข็บ


Plastic Toy:
ตรวจ
- รอยแตก
- สีหลุด
- ข้อต่อ


Figure:
ตรวจ
- paint chip
- accessory
- รอยหัก


ตอบ JSON เท่านั้น:


{
"grade":"",
"condition":"",
"defects":[],
"damage_level":"",
"recommendation":""
}

"""



def load_env():

    path = PROJECT_DIR / ".env"

    if not path.exists():
        return {}

    result={}

    for line in path.read_text().splitlines():

        if "=" in line:

            k,v=line.split("=",1)

            result[k.strip()] = v.strip()


    return result




def create_prompt(data):


    return f"""

ประเภทสินค้า:
{data.get('productType')}


วัสดุ:
{data.get('material')}


อายุสินค้า:
{data.get('age')}


ขนาด:
{data.get('size')}


รายละเอียด:
{data.get('description')}


วิเคราะห์สินค้าและรูปภาพ

"""




def gemini_analyze(data, images):


    env=load_env()

    key=env.get("GEMINI_API_KEY")

    model=env.get(
        "GEMINI_MODEL",
        "gemini-2.5-flash"
    )


    parts=[]


    parts.append({

        "text":
        create_prompt(data)

    })


    for img in images:


        encoded=base64.b64encode(
            img["data"]
        ).decode()


        parts.append({

            "inline_data":
            {

                "mime_type":
                img["type"],


                "data":
                encoded
            }

        })



    body={

        "systemInstruction":
        {

            "parts":[
                {
                    "text":
                    QUALITY_SYSTEM_PROMPT
                }
            ]

        },


        "contents":[

            {
                "parts":parts
            }

        ]

    }



    url=f"{GEMINI_API}/models/{model}:generateContent"



    req=urllib.request.Request(

        url,

        data=json.dumps(body).encode(),

        headers={

            "Content-Type":
            "application/json",


            "x-goog-api-key":
            key

        }

    )


    response=urllib.request.urlopen(req)


    result=json.loads(
        response.read()
    )


    text=result["candidates"][0]["content"]["parts"][0]["text"]


    return json.loads(text)




class Handler(BaseHTTPRequestHandler):


    def do_POST(self):


        if self.path != "/api/analyze":

            self.send_error(404)

            return



        form=cgi.FieldStorage(

            fp=self.rfile,

            headers=self.headers,

            environ={

                "REQUEST_METHOD":"POST",

                "CONTENT_TYPE":
                self.headers["Content-Type"]

            }

        )


        data={

            "productType":
            form.getvalue("productType"),


            "material":
            form.getvalue("material"),


            "age":
            form.getvalue("age"),


            "size":
            form.getvalue("size"),


            "description":
            form.getvalue("description")

        }



        images=[]



        for item in form.list or []:


            if item.filename:


                images.append({

                    "type":
                    item.type,


                    "data":
                    item.file.read()

                })



        result=gemini_analyze(
            data,
            images
        )



        output={

            "success":True,

            "result":result

        }



        self.send_response(200)

        self.send_header(
            "Content-Type",
            "application/json"
        )

        self.end_headers()


        self.wfile.write(

            json.dumps(
                output,
                ensure_ascii=False
            ).encode()

        )





def main():

    server=ThreadingHTTPServer(

        (
            HOST,
            PORT
        ),

        Handler

    )


    print(
        f"Running http://{HOST}:{PORT}"
    )


    server.serve_forever()



if __name__=="__main__":

    main()