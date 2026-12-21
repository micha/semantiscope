// Deliberately wrong implementations, never linked into the normal binary.
#include "components.hpp"
namespace mutants {
class UsableDml:public native::Dml {
public:using Dml::Dml;
protected:semantiscope::generated::dml::Result reject_missing()override{return {false,"missing_ref"};}
};
class ClosedBank:public native::Bank {
public:using Bank::Bank;
protected:semantiscope::generated::bank::Result reject_overdraft()override{
  ++state.rejections;native::dependency("abort");return {false,"insufficient_funds"};
}
};
class WrongStoreState:public native::Store {
public:using Store::Store;
  wire::Json call(const wire::Json& request)override{
    auto result=Store::call(request);
    auto input=wire::decode<semantiscope::generated::store::Input>(request);
    if(input.op=="put"&&wire::decode<semantiscope::generated::store::Result>(result).ok){
      // Correct typed success result; authoritative state is wrong immediately.
      for(auto& entry:state.staged)if(entry.key==input.key){++entry.value;break;}
    }return result;
  }
};
class WrongStoreResult:public native::Store {
public:using Store::Store;
  wire::Json call(const wire::Json& request)override{
    auto result=Store::call(request);auto typed=wire::decode<semantiscope::generated::store::Result>(result);
    if(wire::decode<semantiscope::generated::store::Input>(request).op=="begin")typed.ok=false;
    return wire::encode(typed);
  }
};
}
int main(int argc,char** argv){
  if(argc!=3){std::cerr<<"usage: mutants store|dml|bank state|result|rejection\n";return 2;}
  std::string fault=argv[2];
  return native::serve(argv[1],[&](const std::string& mode,const wire::Json& initial)->std::unique_ptr<native::Endpoint>{
    if(fault=="rejection"&&mode=="dml")return std::make_unique<mutants::UsableDml>(initial);
    if(fault=="rejection"&&mode=="bank")return std::make_unique<mutants::ClosedBank>(initial);
    if(fault=="state"&&mode=="store")return std::make_unique<mutants::WrongStoreState>(initial);
    if(fault=="result"&&mode=="store")return std::make_unique<mutants::WrongStoreResult>(initial);
    wire::fail("unknown defect injection");
  });
}
