#pragma once
// Normal native implementations. No oracle, scenarios, or defect selection.
#include <memory>
#include "json.hpp"
namespace native {
namespace g=semantiscope::generated;
using wire::Json;
class Endpoint {
public:
  virtual ~Endpoint()=default;
  virtual Json call(const Json& input)=0;
  virtual Json observe() const=0;
  virtual const char* contract() const=0;
};
class Store:public Endpoint {
protected:
  g::store::State state;
  static g::store::Result answer(bool ok,const char* code,bool found=false,std::int64_t value=0){return {ok,code,found,value};}
public:
  explicit Store(const Json& initial):state(wire::decode<g::store::State>(initial)){}
  const char* contract()const override{return "store";}
  Json observe()const override{return wire::encode(state);}
  Json call(const Json& input)override{
    auto req=wire::decode<g::store::Input>(input);
    g::store::Result result;
    if(req.op=="begin"){
      if(state.active)result=answer(false,"already_active");
      else{state.staged=state.published;state.active=true;result=answer(true,"begun");}
    }else if(req.op!="get"&&req.op!="put"&&req.op!="commit"&&req.op!="abort")result=answer(false,"unknown_operation");
    else if(!state.active)result=answer(false,"inactive");
    else if(req.op=="get"||req.op=="put"){
      result=answer(false,"missing");
      for(auto& entry:state.staged)if(entry.key==req.key){
        if(req.op=="put"){entry.value=req.value;result=answer(true,"written",true,req.value);}
        else result=answer(true,"found",true,entry.value);
        break;
      }
    }else if(req.op=="commit"){
      state.published=state.staged;state.staged.clear();state.active=false;result=answer(true,"committed");
    }else{state.staged.clear();state.active=false;result=answer(true,"aborted");}
    return wire::encode(result);
  }
};
inline g::store::Result dependency(const char* op,const std::string& key="",std::int64_t value=0){
  wire::send(wire::envelope("Call",wire::encode(g::store::Input{op,key,value})));
  auto reply=wire::receive();return wire::decode<g::store::Result>(wire::payload(reply,"Return"));
}
class Dml:public Endpoint {
protected:
  g::dml::OwnState state;
  virtual g::dml::Result reject_missing(){state.poisoned=true;return {false,"missing_ref"};}
public:
  explicit Dml(const Json& initial):state(wire::decode<g::dml::OwnState>(initial)){}
  const char* contract()const override{return "dml";}
  Json observe()const override{return wire::encode(state);}
  Json call(const Json& input)override{
    auto req=wire::decode<g::dml::Input>(input);g::dml::Result result;
    if(req.op=="begin"){
      auto reply=dependency("begin");if(reply.ok)state.poisoned=false;result={reply.ok,reply.code};
    }else if(req.op=="set_ref"){
      if(state.poisoned)result={false,"poisoned"};
      else{
        auto reply=dependency("get",req.name);
        if(reply.code=="inactive")result={false,"no_writer"};
        else if(!reply.found)result=reject_missing();
        else if(req.target!=2&&req.target!=3){state.poisoned=true;result={false,"missing_object"};}
        else{auto write=dependency("put",req.name,req.target);if(!write.ok)wire::fail("store put rejected after successful read");result={true,"staged"};}
      }
    }else if(req.op=="commit"){
      if(state.poisoned){auto reply=dependency("abort");if(!reply.ok)wire::fail("poisoned writer lost its transaction");state.poisoned=false;result={false,"poisoned"};}
      else{auto reply=dependency("commit");result=reply.ok?g::dml::Result{true,"committed"}:g::dml::Result{false,"no_writer"};}
    }else result={false,"unknown_operation"};
    return wire::encode(result);
  }
};
class Bank:public Endpoint {
protected:
  g::bank::OwnState state;
  virtual g::bank::Result reject_overdraft(){++state.rejections;return {false,"insufficient_funds"};}
public:
  explicit Bank(const Json& initial):state(wire::decode<g::bank::OwnState>(initial)){}
  const char* contract()const override{return "bank";}
  Json observe()const override{return wire::encode(state);}
  Json call(const Json& input)override{
    auto req=wire::decode<g::bank::Input>(input);g::bank::Result result;
    if(req.op=="begin"){auto reply=dependency("begin");result={reply.ok,reply.code};}
    else if(req.op=="pay"){
      auto source=dependency("get",req.source);
      if(source.code=="inactive")result={false,"no_batch"};
      else if(!source.found)result={false,"unknown_account"};
      else{
        auto target=dependency("get",req.target);
        if(!target.found)result={false,"unknown_account"};
        else if(req.amount<=0)result={false,"invalid_amount"};
        else if(source.value<req.amount)result=reject_overdraft();
        else{
          if(req.source!=req.target){
            if(target.value>9007199254740991LL-req.amount)wire::fail("balance exceeds wire integer bound");
            auto a=dependency("put",req.source,source.value-req.amount);
            auto b=dependency("put",req.target,target.value+req.amount);
            if(!a.ok||!b.ok)wire::fail("store put rejected after successful read");
          }result={true,"staged"};
        }
      }
    }else if(req.op=="commit"){auto reply=dependency("commit");result=reply.ok?g::bank::Result{true,"committed"}:g::bank::Result{false,"no_batch"};}
    else result={false,"unknown_operation"};
    return wire::encode(result);
  }
};
template<class Factory>int serve(const std::string& mode,Factory factory){
  try{
    auto init=wire::receive();auto endpoint=factory(mode,wire::payload(init,"Init"));
    wire::send(wire::envelope("Ready",Json(Json::Object{{"schema_id",Json(std::string(g::schema_id))},{"contract",Json(endpoint->contract())}})));
    for(std::string line;std::getline(std::cin,line);){auto message=wire::parse(line);const auto& tag=message.at("tag").string();
      if(tag=="Observe"){if(message.object().size()!=1)wire::fail("bad Observe");wire::send(wire::envelope("State",endpoint->observe()));}
      else wire::send(wire::envelope("Return",endpoint->call(wire::payload(message,"Call"))));
    }return 0;
  }catch(const std::exception& error){std::cerr<<"fatal protocol/implementation error: "<<error.what()<<'\n';return 2;}
}
inline std::unique_ptr<Endpoint> make(const std::string& mode,const Json& initial){
  if(mode=="store")return std::make_unique<Store>(initial);
  if(mode=="dml")return std::make_unique<Dml>(initial);
  if(mode=="bank")return std::make_unique<Bank>(initial);
  wire::fail("unknown native component");
}
}
