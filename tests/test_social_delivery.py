import pytest

from alertasilente.database import Database
from alertasilente.device_sync import DeviceSync
from alertasilente.rooms import Rooms

def test_two_rooms_private_turns_and_non_members():
    db=Database()
    rooms=Rooms(db)
    def call(user,op,**data):return rooms.handle(user,{"op":op,**data})
    first=call("ana","create",name="Almuerzo")["id"]
    second=call("ana","create",name="Aula")["id"]
    call("luis","join",room=first)
    with pytest.raises(ValueError):call("luis","read",room=second)
    call("luis","take",room=first)
    with pytest.raises(ValueError):call("ana","take",room=first)
    call("ana","post",room=first,kind="turno",body="Quiero hablar")
    call("luis","post",room=first,kind="voz",body="Hola")
    call("luis","release",room=first)
    with pytest.raises(ValueError):call("luis","post",room=first,kind="voz",body="sin turno")
    assert [m["author"] for m in call("ana","read",room=first)["messages"] if m["kind"]!="sistema"]==["ana","luis"]
    assert [m for m in call("ana","read",room=second)["messages"] if m["kind"]!="sistema"]==[]
    db.close()

def test_ticket_call_and_acknowledge():
    db=Database(); rooms=Rooms(db)
    def call(user,op,**data):return rooms.handle(user,{"op":op,**data})
    desk=call("recepcion","newDesk",name="Recepción")["id"]
    call("ana","ticket",desk=desk,number="A-17")
    with pytest.raises(ValueError):call("ana","call",desk=desk,number="A-17",place="3")
    call("recepcion","call",desk=desk,number="A-17",place="3")
    call("ana","here",desk=desk)
    assert call("recepcion","desks")["desks"][0]["tickets"][0]["state"]=="Ya voy"
    db.close()

def test_sync_recovery_deduplicates_and_isolates_accounts():
    db=Database(); sync=DeviceSync(db)
    cursor=sync.poll("ana",{"device":"phone"})["cursor"]
    event={"key":"knock","title":"Golpes"}
    assert sync.store(event,"ana","local-1")[1]
    assert not sync.store(event,"ana","local-1")[1]
    sync.store(event,"","pc-1")
    d=sync.poll("ana",{"device":"phone","cursor":cursor})
    assert len(d["records"])==2
    assert len(sync.poll("pepe",{"device":"phone","cursor":cursor})["records"])==1
    d=sync.poll("ana",{"op":"viewed","event":"pc-1","device":"phone","cursor":d["cursor"]})
    assert d["records"]==[] and d["viewed"][0]["event"]=="pc-1"
    db.close()
