async function analyze(){


let form=new FormData();


form.append(
"productType",
"squishy"
);


form.append(
"material",
"PU foam"
);


form.append(
"age",
"3 years"
);


form.append(
"size",
"10 cm"
);


form.append(
"description",
"มีรอยแตกด้านข้าง"
);



let image =
document.querySelector("#image").files[0];


form.append(
"images",
image
);



let res =
await fetch(
"http://127.0.0.1:8000/api/analyze",
{
method:"POST",
body:form
}
);



let data =
await res.json();



console.log(data);

}